// 이 PC 등록: tells the school's ledger (정보화기기) what this computer is. The teacher types 관리번호 and picks the place.
//
// Read from this computer, and nothing else: its name, maker and model, BIOS serial number and Windows version. The window
// shows exactly what will be sent, and nothing is sent until [등록] is pressed: the same program may run on a teacher's own
// laptop. A registered PC sends the same facts again once a day (server side: app/server/pcs.py).
//
// The same [등록] adds this PC's working network printers to the school's printer list, when the server says it takes
// them. They are looked for here, because the server may be on another network; only the ticked ones are sent, only then.
using System;
using System.Collections;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Management;
using System.Net;
using System.Net.Sockets;
using System.Text.RegularExpressions;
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

    public class Printer
    {
        public string Name = "", Port = "", Host = "", Driver = "", Ip = "";
        public bool Offline, Ipp, Ok;
        public int Status, Error;                               // Win32_Printer PrinterStatus, DetectedErrorState
        public override string ToString() { return string.Join("  ·  ", new[] { Name, Ip, Driver }.Where(s => s != "").ToArray()); }
    }

    public static class PrinterScan
    {
        public const int Limit = 20;                            // the server takes no more in one request
        static readonly int[] Ports = { 9100, 631, 515 };

        /// A school-network IPv4 address of one machine, written the usual way, or "".
        public static string Private(string s)
        {
            IPAddress a;
            if (!IPAddress.TryParse(s, out a) || a.AddressFamily != AddressFamily.InterNetwork || a.ToString() != s) return "";
            var b = a.GetAddressBytes();
            if (b[3] == 0 || b[3] == 255) return "";            // network and broadcast (the server refuses them too)
            return b[0] == 10 || b[0] == 172 && b[1] >= 16 && b[1] <= 31 || b[0] == 192 && b[1] == 168 ? s : "";
        }

        /// The first school-network IPv4 address anywhere in these texts; failing that, the first host name in a URL.
        /// A device may give its IPv6 address first.
        public static string FirstHost(IEnumerable<string> texts)
        {
            var all = texts.Select(t => t ?? "").ToList();
            var ip = all.SelectMany(t => Regex.Matches(t, @"(?<![\d.])\d{1,3}(\.\d{1,3}){3}(?![\d.])").Cast<Match>()).Select(m => Private(m.Value)).FirstOrDefault(s => s != "");
            if (ip != null) return ip;
            Uri u;
            return all.Select(t => Uri.TryCreate(t, UriKind.Absolute, out u) && u.HostNameType == UriHostNameType.Dns ? u.Host : "").FirstOrDefault(h => h != "") ?? "";
        }

        /// The host a queue prints to. "" for USB, virtual (PDF …) and shared printers: their port names no printer.
        static string HostOf(Printer p)
        {
            if (p.Port.StartsWith(@"\\") || p.Name.StartsWith(@"\\")) return "";      // \\other-pc\queue: that PC, not a printer
            if (p.Host != "") return p.Host;
            Uri u;
            if (Uri.TryCreate(p.Port, UriKind.Absolute, out u) && (u.Scheme == "http" || u.Scheme == "https" || u.Scheme == "ipp" || u.Scheme == "ipps")) return u.Host;
            return Regex.Match(p.Port, @"(?<![\d.])\d{1,3}(\.\d{1,3}){3}(?![\d.])").Value;
        }

        static bool Literal(string host) { IPAddress a; return IPAddress.TryParse(host, out a); }

        /// Wait this long at most. Never throws, and a task that fails, now or later, is not left unobserved.
        static void Finish(Task[] tasks, int milliseconds) { Task.WhenAll(tasks).ContinueWith(t => { var seen = t.Exception; }, TaskContinuationOptions.ExecuteSynchronously).Wait(milliseconds); }

        /// All names looked up at once, two seconds for the lot: one that no longer resolves must not use up the window's wait.
        static Dictionary<string, string> Resolve(IEnumerable<string> names)
        {
            var asked = new Dictionary<string, Task<IPAddress[]>>(StringComparer.OrdinalIgnoreCase);
            foreach (var name in names.Distinct(StringComparer.OrdinalIgnoreCase))
                try { asked[name] = Dns.GetHostAddressesAsync(name); }
                catch (Exception) { }                           // not a name at all
            Finish(asked.Values.ToArray<Task>(), 2000);
            return asked.Where(a => a.Value.Status == TaskStatus.RanToCompletion)
                .ToDictionary(a => a.Key, a => FirstHost(a.Value.Result.Select(x => x.ToString())), StringComparer.OrdinalIgnoreCase);
        }

        /// Offline, stopped, or an error Windows reports: no paper, no toner, door open, jam, offline, service, bin full.
        public static bool Broken(Printer p) { return p.Offline || p.Status == 6 || p.Status == 7 || p.Error == 4 || p.Error >= 6 && p.Error <= 11; }

        static string Text(string s, int max)
        {
            s = Regex.Replace(s ?? "", @"[\x00-\x1f\x7f-\x9f\u2028\u2029]", " ").Trim();
            return s.Length > max ? s.Substring(0, max).Trim() : s;
        }

        /// The queues that have an address, one per address (a healthy queue first). Ok: not reported broken.
        /// A broken queue is not looked up by name: it is only counted when its address is written in the port.
        public static List<Printer> Sift(IEnumerable<Printer> queues)
        {
            var all = queues.OrderBy(q => Broken(q) ? 1 : 0).ToList();
            var names = Resolve(all.Where(q => !Broken(q)).Select(HostOf).Where(h => h != "" && !Literal(h)));
            var found = new List<Printer>();
            foreach (var p in all)
            {
                string host = HostOf(p), ip;
                p.Ip = Literal(host) ? Private(host) : names.TryGetValue(host, out ip) ? Private(ip) : "";
                p.Name = Text(p.Name, 60);
                p.Driver = Text(p.Driver, 120);
                // Windows' own stand-in drivers do not work over the plain port [연결하기] makes: leave it to IPP.
                if (p.Driver.StartsWith("Microsoft ") && (p.Driver.Contains("IPP") || p.Driver.Contains("Point and Print"))) p.Driver = "";
                p.Ok = !Broken(p);
                if (p.Ip != "" && p.Name != "" && !found.Any(f => f.Ip == p.Ip)) found.Add(p);
            }
            return found;
        }

        /// Which of these ports answer, tried together.
        public static bool[] OpenPorts(string ip, int[] ports, int milliseconds) { return Knock(new[] { ip }, ports, milliseconds)[0]; }

        /// The same for several addresses under one wait, on this thread only. A connection reports back on a thread-pool
        /// thread, so pool threads that sit waiting (there are as few as cores) would delay even a printer that answers at once.
        static bool[][] Knock(string[] ips, int[] ports, int milliseconds)
        {
            var clients = new List<TcpClient>();
            try
            {
                var tries = ips.Select(ip => ports.Select(port =>
                {
                    try
                    {
                        var c = new TcpClient(AddressFamily.InterNetwork);
                        clients.Add(c);
                        return c.ConnectAsync(IPAddress.Parse(ip), port);
                    }
                    catch (Exception) { return null; }          // one that fails is only itself
                }).ToArray()).ToArray();
                Finish(tries.SelectMany(t => t).Where(t => t != null).ToArray(), milliseconds);
                return tries.Select(one => one.Select(t => t != null && t.Status == TaskStatus.RanToCompletion).ToArray()).ToArray();
            }
            finally { foreach (var c in clients) c.Close(); }   // ends the ones still trying
        }

        /// Try the printing ports of those Windows calls healthy, eight printers at a time.
        public static List<Printer> Check(List<Printer> found)
        {
            var healthy = found.Where(p => p.Ok).ToList();
            for (int at = 0; at < healthy.Count; at += 8)
            {
                var some = healthy.Skip(at).Take(8).ToList();
                var open = Knock(some.Select(p => p.Ip).ToArray(), Ports, 1500);
                for (int i = 0; i < some.Count; i++)
                {
                    some[i].Ok = open[i].Any(o => o);
                    some[i].Ipp = open[i][1];                   // 631
                }
            }
            return found;
        }

        static IEnumerable<ManagementObject> Query(string wql)
        {
            using (var q = new ManagementObjectSearcher(wql))
            using (var found = q.Get())
                foreach (ManagementObject o in found) using (o) yield return o;
        }

        static string Str(ManagementObject o, string name) { return Convert.ToString(o[name] ?? "").Trim(); }

        /// The address of a printer Windows added by itself (WSD port): kept with the device, not with the port.
        static string Discovered(string printer)
        {
            var places = new List<string>();
            try
            {
                string id;
                using (var k = Registry.LocalMachine.OpenSubKey(@"SYSTEM\CurrentControlSet\Control\Print\Printers\" + printer + @"\PnPData"))
                    id = k == null ? "" : Convert.ToString(k.GetValue("DeviceContainerId") ?? "");
                if (id == "") return "";
                using (var all = Registry.LocalMachine.OpenSubKey(@"SYSTEM\CurrentControlSet\Enum\SWD\DAFWSDProvider"))
                {
                    if (all == null) return "";
                    foreach (var name in all.GetSubKeyNames())     // one device may be listed more than once
                        using (var d = all.OpenSubKey(name))
                        {
                            if (d == null || !string.Equals(Convert.ToString(d.GetValue("ContainerID")), id, StringComparison.OrdinalIgnoreCase)) continue;
                            object at = d.GetValue("LocationInformation");
                            var many = at as string[];
                            if (many != null) places.AddRange(many);
                            else places.Add(Convert.ToString(at));
                        }
                }
            }
            catch (Exception) { }
            return FirstHost(places);
        }

        public static List<Printer> Read()
        {
            var hosts = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            try { foreach (var o in Query("SELECT Name, HostAddress FROM Win32_TCPIPPrinterPort")) hosts[Str(o, "Name")] = Str(o, "HostAddress"); }
            catch (Exception) { }                               // ports named after their address are still found
            var queues = new List<Printer>();
            foreach (var o in Query("SELECT Name, PortName, DriverName, WorkOffline, PrinterStatus, DetectedErrorState FROM Win32_Printer"))
            {
                try
                {
                    var p = new Printer
                    {
                        Name = Str(o, "Name"), Port = Str(o, "PortName"), Driver = Str(o, "DriverName"), Offline = o["WorkOffline"] is bool && (bool)o["WorkOffline"],
                        Status = Convert.ToInt32(o["PrinterStatus"] ?? 0), Error = Convert.ToInt32(o["DetectedErrorState"] ?? 0)
                    };
                    string host;
                    if (hosts.TryGetValue(p.Port, out host)) p.Host = host;
                    else if (p.Port.StartsWith("WSD", StringComparison.OrdinalIgnoreCase)) p.Host = Discovered(p.Name);
                    queues.Add(p);
                }
                catch (Exception) { }                           // one odd queue is left out, not all of them
            }
            return queues;
        }

        /// Everything the window needs. Slow (WMI, network): never on the window's thread.
        public static List<Printer> Scan() { return Check(Sift(Read())); }

        /// What goes to the server for the ticked ones.
        public static Dictionary<string, object> Body(Dictionary<string, object> place, IEnumerable<Printer> ticked)
        {
            return new Dictionary<string, object>
            {
                { "place", place },
                { "printers", ticked.Take(Limit).Select(p => new Dictionary<string, object> { { "name", p.Name }, { "ip", p.Ip }, { "driver", p.Driver }, { "ipp", p.Ipp } }).ToArray() }
            };
        }
    }

    public class PcForm : Form
    {
        class Place { public string Id, Name; public object Floor; public List<string> Rooms = new List<string>(); public override string ToString() { return Name; } }

        // What the window promises to send. The second is used only when there is a printer list under it.
        const string PcOnly = "이것과 이 PC의 IP 주소만 보냅니다. 설치한 프로그램이나 사용 기록은 모으지 않습니다.\n등록한 뒤에는 하루에 한 번 같은 내용을 새로 고칩니다. 개인 PC라면 등록하지 마세요.",
            WithPrinters = "PC는 위 내용과 이 PC의 IP 주소만, 프린터는 아래에서 체크한 것의 이름·IP·드라이버만 보냅니다. 설치한 프로그램이나 사용 기록은 모으지 않습니다.\n등록한 뒤에는 하루에 한 번 PC 내용을 새로 고칩니다(프린터는 [등록]을 누를 때만). 개인 PC라면 등록하지 마세요.";
        readonly Label only = Ui.Text(PcOnly, 9F, false, Ui.Muted);
        readonly Label state = Ui.Text("불러오는 중입니다.", 10F, false, Ui.Muted), facts = Ui.Text("", 9.5F, false, Ui.Ink);
        readonly TextBox number = new TextBox { MaxLength = 60, Anchor = AnchorStyles.Left | AnchorStyles.Right, Margin = new Padding(0, 4, 0, 12) };
        readonly ComboBox building = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList, Width = 150, Margin = new Padding(0, 4, 8, 12) };
        readonly ComboBox floor = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList, Width = 90, Margin = new Padding(0, 4, 8, 12) };
        readonly ComboBox room = new ComboBox { DropDownStyle = ComboBoxStyle.DropDown, Width = 190, MaxLength = 60, Margin = new Padding(0, 4, 0, 12) };
        readonly Label printerHead = Ui.Text("함께 등록할 프린터", 9.5F, true, Ui.Ink), printerNote = Ui.Text("", 9F, false, Ui.Muted);
        readonly CheckedListBox printers = new CheckedListBox { CheckOnClick = true, HorizontalScrollbar = true, IntegralHeight = false, Width = 460, Margin = new Padding(0, 4, 0, 4) };
        TableLayoutPanel page, printerBlock;
        bool looked;                                            // the list below was shown, so its result is reported
        int unreachable;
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
            var t = page = Ui.Stack(24);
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
            only.MaximumSize = printerNote.MaximumSize = new Size(460, 0);
            only.Margin = new Padding(0, 0, 0, 16);
            t.Controls.Add(only);
            printerNote.Margin = new Padding(0, 4, 0, 16);
            // One block, shown as a whole: rows that appear one by one in the outer table lose their order.
            printerBlock = Ui.Stack(0);
            printerBlock.Controls.Add(printerHead, 0, 0);
            printerBlock.Controls.Add(printers, 0, 1);
            printerBlock.Controls.Add(printerNote, 0, 2);
            printerBlock.Visible = false;
            t.Controls.Add(printerBlock);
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
                number.Focus();                                 // before the printer search: it must not move the cursor later
                object takes;
                if (d.TryGetValue("printers", out takes) && takes is bool && (bool)takes) await FindPrinters();
                if (IsDisposed) return;
                send.Enabled = true;
                Fit(Screen.FromControl(this).WorkingArea);
            }
            catch (ApiError e) { if (!IsDisposed) state.Text = e.Status == 404 ? "이 학교 서버에서는 PC 등록을 쓰지 않습니다." : e.Message; }
            catch (Exception) { if (!IsDisposed) state.Text = "서버의 응답을 읽지 못했습니다. 창을 닫고 다시 열어 주세요."; }
        }

        /// The window grew after it was centred: keep it on the screen, and let a small screen scroll to the buttons.
        void Fit(Rectangle screen)
        {
            PerformLayout();
            if (AutoSize && Height > screen.Height)
            {
                int width = Width;
                AutoSize = false;
                page.Dock = DockStyle.Top;
                AutoScroll = true;
                Size = new Size(width + SystemInformation.VerticalScrollBarWidth, screen.Height);
            }
            Top = Math.Max(screen.Top, Math.Min(Top, screen.Bottom - Height));
        }

        /// [등록] waits for this, so nothing is sent that was not on screen; a PC whose WMI hangs still registers.
        async Task FindPrinters()
        {
            printers.Visible = false;
            printerBlock.Visible = true;
            printerNote.Text = "프린터를 확인하는 중입니다.";
            var scan = Task.Run(() => PrinterScan.Scan());
            bool done = await Task.WhenAny(scan, Task.Delay(10000)) == scan && scan.Status == TaskStatus.RanToCompletion;
            if (IsDisposed) return;
            if (done) ShowPrinters(scan.Result);
            else printerNote.Text = "이 PC의 프린터를 확인하지 못했습니다. PC만 등록합니다.";
        }

        void ShowPrinters(List<Printer> found)
        {
            var working = found.Where(p => p.Ok).ToList();
            var ready = working.Take(PrinterScan.Limit).ToList();
            looked = found.Count > 0;
            unreachable = found.Count - working.Count;
            printers.Items.Clear();
            foreach (var p in ready) printers.Items.Add(p, true);
            printers.Visible = ready.Count > 0;
            only.Text = ready.Count > 0 ? WithPrinters : PcOnly;
            printers.Height = (Math.Min(ready.Count, 4) * printers.ItemHeight) + SystemInformation.HorizontalScrollBarHeight + 8;
            printerNote.Text = (ready.Count > 0 ? "[등록]을 누르면 학교 프린터 목록에 없는 것만 위에서 고른 곳으로 추가합니다. 개인 프린터이거나 다른 곳에 있으면 체크를 푸세요."
                : "함께 등록할 네트워크 프린터가 없습니다.")
                + (working.Count > ready.Count ? "\n한 번에 " + PrinterScan.Limit + "대까지 보냅니다. 나머지 " + (working.Count - ready.Count) + "대는 빠집니다." : "")
                + (unreachable > 0 ? "\n지금 연결되지 않는 프린터 " + unreachable + "대는 보내지 않습니다." : "");
        }

        /// After the PC itself is registered. Whatever happens here, that registration stands.
        async Task<string> SendPrinters(Dictionary<string, object> place)
        {
            try
            {
                var ticked = printers.CheckedItems.Cast<Printer>().ToList();
                int added = 0, known = 0, skipped = 0;
                if (ticked.Count > 0)
                {
                    var r = await Api.Send("/api/agent/printers", PrinterScan.Body(place, ticked));
                    added = Convert.ToInt32(r["added"]);
                    known = Convert.ToInt32(r["known"]);
                    skipped = ((IEnumerable)r["skipped"]).Cast<object>().Count();
                }
                return "프린터: 새로 등록 " + added + "대 · 이미 있음 " + known + "대 · 연결 안 됨 " + unreachable + "대" + (skipped > 0 ? " · 등록할 수 없음 " + skipped + "대" : "");
            }
            catch (ApiError x) { return "PC 등록은 끝났습니다. 프린터는 등록하지 못했습니다: " + x.Message; }
            catch (Exception) { return "PC 등록은 끝났습니다. 프린터 등록 결과는 확인하지 못했습니다."; }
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
            string wrong = null;
            try
            {
                var place = new Dictionary<string, object> { { "b", b == null ? "" : b.Id }, { "f", f == null ? null : f.Floor }, { "room", room.Text.Trim() } };
                var d = await Api.Send("/api/agent/pc", new Dictionary<string, object> { { "info", info }, { "mgmtNo", number.Text.Trim() }, { "place", place } });
                if (IsDisposed) return;
                Show((IDictionary<string, object>)d["pc"], false);
                if (looked)
                {
                    string line = await SendPrinters(place);
                    if (IsDisposed) return;
                    state.Text += "\n" + line;
                    Fit(Screen.FromControl(this).WorkingArea);
                }
            }
            catch (ApiError x) { wrong = x.Message; }
            catch (Exception) { wrong = "서버의 응답을 확인하지 못했습니다. 창을 다시 열어 등록됐는지 확인해 주세요."; }
            finally { if (!IsDisposed) Enabled = true; }        // whatever happened, the window can be used again
            if (wrong != null && !IsDisposed) Ui.Error(this, wrong);
        }
    }
}
