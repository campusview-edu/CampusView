// 이 PC 등록: tells the school's ledger (정보화기기) what this computer is. The teacher types 관리번호 and picks the place.
//
// Read from this computer, and nothing else: its name, maker and model, BIOS serial number and Windows version. The window
// shows exactly what will be sent, and nothing is sent until [등록] is pressed: the same program may run on a teacher's own
// laptop. A registered PC sends the same facts again once a day (server side: app/server/pcs.py).
using System;
using System.Collections;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Management;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Win32;

namespace CampusTray
{
    public static class PcInfo
    {
        static string Reg(string key, string name)
        {
            try { using (var k = Registry.LocalMachine.OpenSubKey(key)) return k == null ? "" : Convert.ToString(k.GetValue(name) ?? "").Trim(); }
            catch (Exception) { return ""; }
        }

        static string Serial()
        {
            try
            {
                using (var q = new ManagementObjectSearcher("SELECT SerialNumber FROM Win32_BIOS"))
                using (var found = q.Get())
                    foreach (ManagementObject o in found) using (o) return Convert.ToString(o["SerialNumber"] ?? "").Trim();
            }
            catch (Exception) { }                               // WMI is broken on some PCs: the rest is still useful
            return "";
        }

        /// "Windows 11 Pro 24H2 (26100)". Windows 11 still calls itself 10 in the registry; the build number tells.
        public static string Windows(string product, string release, string build)
        {
            int n;
            if (int.TryParse(build, out n) && n >= 22000) product = product.Replace("Windows 10", "Windows 11");
            return (product + " " + release).Trim() + (build == "" ? "" : " (" + build + ")");
        }

        public static Dictionary<string, object> Read()
        {
            const string bios = @"HARDWARE\DESCRIPTION\System\BIOS", nt = @"SOFTWARE\Microsoft\Windows NT\CurrentVersion";
            return new Dictionary<string, object>
            {
                { "name", Environment.MachineName }, { "maker", Reg(bios, "SystemManufacturer") }, { "model", Reg(bios, "SystemProductName") },
                { "serial", Serial() }, { "os", Windows(Reg(nt, "ProductName"), Reg(nt, "DisplayVersion"), Reg(nt, "CurrentBuild")) }
            };
        }

        /// Once a day, for a PC the teacher registered. The server is asked first, so an unregistered PC sends nothing.
        public static async Task Refresh()
        {
            var d = await Api.Send("/api/agent/pc", null);
            var pc = d["pc"] as IDictionary<string, object>;
            string state = pc == null ? "" : Convert.ToString(pc["state"]);
            if (state != "linked" && state != "wait") return;
            var info = await Task.Run(() => Read());
            await Api.Send("/api/agent/pc", new Dictionary<string, object> { { "info", info } });
        }
    }

    public class PcForm : Form
    {
        class Place { public string Id, Name; public object Floor; public List<string> Rooms = new List<string>(); public override string ToString() { return Name; } }

        readonly Label state = Ui.Text("불러오는 중입니다.", 10F, false, Ui.Muted), facts = Ui.Text("", 9.5F, false, Ui.Ink);
        readonly TextBox number = new TextBox { MaxLength = 60, Anchor = AnchorStyles.Left | AnchorStyles.Right, Margin = new Padding(0, 4, 0, 12) };
        readonly ComboBox building = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList, Width = 150, Margin = new Padding(0, 4, 8, 12) };
        readonly ComboBox floor = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList, Width = 90, Margin = new Padding(0, 4, 8, 12) };
        readonly ComboBox room = new ComboBox { DropDownStyle = ComboBoxStyle.DropDown, Width = 190, MaxLength = 60, Margin = new Padding(0, 4, 0, 12) };
        readonly Button send;
        readonly Dictionary<string, List<Place>> floors = new Dictionary<string, List<Place>>();
        Dictionary<string, object> info;

        public PcForm()
        {
            Ui.Setup(this, "이 PC 등록");
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = MinimizeBox = false;
            AutoSize = true;
            AutoSizeMode = AutoSizeMode.GrowAndShrink;
            SuspendLayout();
            var t = Ui.Stack(24);
            t.MinimumSize = new Size(500, 0);
            t.Controls.Add(Ui.Text("학교 PC를 관리대장에 등록하기", 14F, true, Ui.Ink));
            state.MaximumSize = facts.MaximumSize = new Size(460, 0);
            state.Margin = new Padding(0, 8, 0, 16);
            t.Controls.Add(state);
            t.Controls.Add(Ui.Text("관리번호 (PC에 붙은 라벨)", 9.5F, true, Ui.Ink));
            t.Controls.Add(number);
            t.Controls.Add(Ui.Text("있는 곳 (건물 · 층 · 교실)", 9.5F, true, Ui.Ink));
            t.Controls.Add(Ui.Row(building, floor, room));
            t.Controls.Add(Ui.Text("학교 서버로 보내는 내용", 9.5F, true, Ui.Ink));
            facts.Margin = new Padding(0, 4, 0, 4);
            t.Controls.Add(facts);
            var only = Ui.Text("이것과 이 PC의 IP 주소만 보냅니다. 설치한 프로그램이나 사용 기록은 모으지 않습니다.\n등록한 뒤에는 하루에 한 번 같은 내용을 새로 고칩니다. 개인 PC라면 등록하지 마세요.", 9F, false, Ui.Muted);
            only.Margin = new Padding(0, 0, 0, 16);
            t.Controls.Add(only);
            send = Ui.Button("등록", true, Send);
            send.Enabled = false;
            t.Controls.Add(Ui.Row(send, Ui.Button("닫기", false, delegate { Close(); })));
            AcceptButton = send;
            Controls.Add(t);
            building.SelectedIndexChanged += delegate { FillFloors(); };
            floor.SelectedIndexChanged += delegate { FillRooms(); };
            ResumeLayout(false);
            PerformAutoScale();
            PerformLayout();
            Load += async delegate { await Open(); };
        }

        static string FloorName(int f) { return f < 0 ? "지하 " + -f + "층" : f + "층"; }

        async Task Open()
        {
            try
            {
                info = await Task.Run(() => PcInfo.Read());
                var d = await Api.Send("/api/agent/pc", null);
                if (IsDisposed) return;
                facts.Text = "PC 이름: " + info["name"] + "\n제조사·모델: " + (info["maker"] + " " + info["model"]).Trim() + "\nBIOS 일련번호: " + (Convert.ToString(info["serial"]) == "" ? "(읽을 수 없음)" : info["serial"]) + "\n윈도우: " + info["os"];
                building.Items.Add(new Place { Id = "", Name = "(건물 고르기)" });
                foreach (var b in ((IEnumerable)d["buildings"]).OfType<IDictionary<string, object>>())
                {
                    string id = Convert.ToString(b["id"]);
                    building.Items.Add(new Place { Id = id, Name = Convert.ToString(b["name"]) });
                    var rooms = (IDictionary<string, object>)b["rooms"];
                    floors[id] = ((IEnumerable)b["floors"]).Cast<object>().Select(f => new Place
                    {
                        Name = FloorName(Convert.ToInt32(f)), Floor = f,
                        Rooms = rooms.ContainsKey(Convert.ToString(f)) ? ((IEnumerable)rooms[Convert.ToString(f)]).OfType<string>().ToList() : new List<string>()
                    }).ToList();
                }
                building.SelectedIndex = 0;
                Show((IDictionary<string, object>)d["pc"], true);
                send.Enabled = true;
                number.Focus();
            }
            catch (ApiError e) { if (!IsDisposed) state.Text = e.Status == 404 ? "이 학교 서버에서는 PC 등록을 쓰지 않습니다." : e.Message; }
        }

        void FillFloors()
        {
            var b = building.SelectedItem as Place;
            floor.Items.Clear();
            room.Items.Clear();
            if (b == null || b.Id == "") return;
            foreach (var f in floors[b.Id]) floor.Items.Add(f);
        }

        void FillRooms()
        {
            var f = floor.SelectedItem as Place;
            room.Items.Clear();
            if (f != null) room.Items.AddRange(f.Rooms.Distinct().ToArray());
        }

        void Show(IDictionary<string, object> pc, bool fill)
        {
            string s = Convert.ToString(pc["state"]);
            state.ForeColor = s == "wait" ? Ui.Danger : s == "linked" ? Ui.Accent : Ui.Muted;
            state.Text = s == "linked" ? "등록되어 있습니다. 자리를 옮겼다면 있는 곳을 바꾸고 다시 [등록]을 누르세요."
                : s == "wait" ? "관리자가 확인하는 중입니다. 더 하실 일은 없습니다.\n(" + pc["reason"] + ")"
                : s == "dropped" ? "관리자가 이 등록을 지웠습니다. 관리번호를 확인하고 다시 등록할 수 있습니다."
                : "관리번호와 있는 곳만 적으면 나머지는 자동으로 채웁니다.";
            send.Text = s == "none" || s == "dropped" ? "등록" : "다시 등록";
            if (!fill || !pc.ContainsKey("place")) return;
            var p = (IDictionary<string, object>)pc["place"];
            number.Text = Convert.ToString(pc["mgmtNo"]);
            foreach (Place b in building.Items) if (b.Id != "" && b.Id == Convert.ToString(p["b"])) { building.SelectedItem = b; break; }
            foreach (Place f in floor.Items) if (Convert.ToString(f.Floor) == Convert.ToString(p["f"])) { floor.SelectedItem = f; break; }
            room.Text = Convert.ToString(p["room"]);
        }

        async void Send(object sender, EventArgs e)
        {
            var b = building.SelectedItem as Place;
            var f = floor.SelectedItem as Place;
            if (number.Text.Trim() == "") { Ui.Error(this, "관리번호를 적어 주세요. PC에 붙은 라벨에 있습니다."); return; }
            if (f == null && room.Text.Trim() == "") { Ui.Error(this, "이 PC가 있는 곳을 고르거나 적어 주세요."); return; }
            Enabled = false;
            try
            {
                var place = new Dictionary<string, object> { { "b", b == null ? "" : b.Id }, { "f", f == null ? null : f.Floor }, { "room", room.Text.Trim() } };
                var d = await Api.Send("/api/agent/pc", new Dictionary<string, object> { { "info", info }, { "mgmtNo", number.Text.Trim() }, { "place", place } });
                if (IsDisposed) return;
                Enabled = true;
                Show((IDictionary<string, object>)d["pc"], false);
            }
            catch (ApiError x)
            {
                if (IsDisposed) return;
                Enabled = true;
                Ui.Error(this, x.Message);
            }
        }
    }
}
