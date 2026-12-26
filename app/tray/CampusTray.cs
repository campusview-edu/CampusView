// CampusView 알림: the tray program for 기한 알림. One teacher, one computer.
//
// It asks the school server once a minute (/api/agent/me, with the token received when the teacher connected) and shows
// deadlines that came near in a small window at the bottom right. The teacher can also make, change and finish deadlines.
// It talks to the school server only. The server decides what is due; nothing but the address and the token is kept here,
// the token encrypted for this Windows user (DPAPI).
//
// C# 5 and .NET Framework 4 only, so the csc.exe that is part of Windows builds it (build/build-tray.ps1).
//   CampusTray.exe                      normal start
//   CampusTray.exe --data <folder>      keep the settings in another folder (tests)
//   CampusTray.exe --updated            started by an older copy that just replaced itself (see Updater)
//
// Updates: a few minutes after start and then every six hours it asks the same school server which tray program it
// serves (/api/version). When that one is newer, it downloads /CampusTray.exe from the server, swaps the file and starts
// again. The school server gets a new tray only when the school installs a new CampusView, so the trays follow the server.
// BuildInfo (the version) is written by build/build-tray.ps1.
using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Linq;
using System.Net;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("CampusView 알림")]
[assembly: AssemblyProduct("CampusView")]
[assembly: AssemblyDescription("기한 알림 트레이 프로그램")]

namespace CampusTray
{
    // ------------------------------------------------------------------ start
    static class Program
    {
        public static string[] Args = new string[0];
        public static bool Updated;

        [STAThread]
        static void Main(string[] args)
        {
            Args = args;
            Updated = Array.IndexOf(args, "--updated") >= 0;
            int at = Array.IndexOf(args, "--data");
            if (at >= 0 && at + 1 < args.Length) Config.Folder = Path.GetFullPath(args[at + 1]);
            string tag = "CampusTray-" + BitConverter.ToString(MD5.Create().ComputeHash(Encoding.UTF8.GetBytes(Config.Folder.ToLowerInvariant()))).Replace("-", "");
            bool first;
            using (var mutex = new Mutex(false, @"Local\" + tag))
            using (var show = new EventWaitHandle(false, EventResetMode.AutoReset, @"Local\" + tag + "-show"))
            using (var quit = new EventWaitHandle(false, EventResetMode.AutoReset, @"Local\" + tag + "-quit"))
            {
                first = Take(mutex, 0);
                if (!first)
                {
                    // A freshly downloaded copy replaces the one that is running; the same copy only brings it forward.
                    if (Startup.IsInstalledCopy && !Updated) { show.Set(); return; }
                    quit.Set();
                    if (!Take(mutex, 8000)) { show.Set(); return; }
                }
                quit.Reset();
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                Application.ThreadException += delegate(object s, ThreadExceptionEventArgs e) { Ui.Error(null, "문제가 생겼습니다.\n" + e.Exception.Message); };
                Application.Run(new Tray(show, quit));
                mutex.ReleaseMutex();
            }
        }

        static bool Take(Mutex m, int ms)
        {
            try { return m.WaitOne(ms); } catch (AbandonedMutexException) { return true; }
        }
    }

    // ------------------------------------------------------------------ settings kept on this computer
    public static class Config
    {
        public static string Folder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "CampusTray");
        public static string Server = "", Token = "", Name = "";
        static string FilePath { get { return Path.Combine(Folder, "connection.json"); } }
        public static bool Connected { get { return Server != "" && Token != ""; } }

        public static void Load()
        {
            try
            {
                var d = new JavaScriptSerializer().Deserialize<Dictionary<string, string>>(File.ReadAllText(FilePath, Encoding.UTF8));
                byte[] raw = ProtectedData.Unprotect(Convert.FromBase64String(d["token"]), null, DataProtectionScope.CurrentUser);
                Server = d["server"]; Name = d["name"]; Token = Encoding.UTF8.GetString(raw);
            }
            catch (Exception) { Server = Token = Name = ""; }      // no file, or one from another Windows user: connect again
        }

        public static void Save()
        {
            Directory.CreateDirectory(Folder);
            var d = new Dictionary<string, string>();
            d["server"] = Server; d["name"] = Name;
            d["token"] = Convert.ToBase64String(ProtectedData.Protect(Encoding.UTF8.GetBytes(Token), null, DataProtectionScope.CurrentUser));
            File.WriteAllText(FilePath, new JavaScriptSerializer().Serialize(d), new UTF8Encoding(false));
        }

        public static void Clear()
        {
            Server = Token = Name = "";
            try { File.Delete(FilePath); } catch (IOException) { }
        }
    }

    // ------------------------------------------------------------------ start with Windows (this user only)
    public static class Startup
    {
        const string RunKey = @"Software\Microsoft\Windows\CurrentVersion\Run", ValueName = "CampusTray";
        public static string Installed { get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "CampusTray", "CampusTray.exe"); } }
        public static bool IsInstalledCopy { get { return string.Equals(Application.ExecutablePath, Installed, StringComparison.OrdinalIgnoreCase); } }

        public static bool On
        {
            get { using (var k = Registry.CurrentUser.OpenSubKey(RunKey)) return k != null && k.GetValue(ValueName) != null; }
        }

        public static void Set(bool on)
        {
            using (var k = Registry.CurrentUser.CreateSubKey(RunKey))
            {
                if (!on) { k.DeleteValue(ValueName, false); return; }
                Copy();
                k.SetValue(ValueName, "\"" + Installed + "\"");
            }
        }

        /// The download folder gets cleaned, so the copy that starts with Windows lives in its own folder.
        public static void Copy()
        {
            if (IsInstalledCopy) return;
            Directory.CreateDirectory(Path.GetDirectoryName(Installed));
            File.Copy(Application.ExecutablePath, Installed, true);
        }
    }

    // ------------------------------------------------------------------ new versions from the school server
    public static class Updater
    {
        public static readonly Version Current = Parse(BuildInfo.Version);
        public static string Old { get { return Application.ExecutablePath + ".old"; } }

        public static Version Parse(string s)
        {
            var m = Regex.Match(s ?? "", @"^(\d+)\.(\d+)\.(\d+)");
            if (!m.Success) return null;
            var v = new Version(int.Parse(m.Groups[1].Value), int.Parse(m.Groups[2].Value), int.Parse(m.Groups[3].Value));
            return v.Major == 0 && v.Minor == 0 && v.Build == 0 ? null : v;     // 0.0.0: a development build, never replaced
        }

        public static void CleanUp()
        {
            try { if (File.Exists(Old)) File.Delete(Old); } catch (Exception) { }
        }

        /// The version the school server offers, or null when it offers none (or this is a development build).
        public static Version Offered(string server)
        {
            if (Current == null) return null;
            var d = Api.Call(server, "", "/api/version", null);
            object v;
            return d.TryGetValue("trayVersion", out v) && v != null ? Parse(Convert.ToString(v)) : null;
        }

        /// Downloads the newer program from the same school server and puts it where this one is. True when it is ready to start.
        public static bool Fetch(string server)
        {
            var offered = Offered(server);
            if (offered == null || offered <= Current) return false;
            string exe = Application.ExecutablePath, fresh = exe + ".new";
            var req = (HttpWebRequest)WebRequest.Create(server + "/CampusTray.exe");
            req.Proxy = null;
            req.Timeout = req.ReadWriteTimeout = 60000;
            req.AllowAutoRedirect = false;
            req.UserAgent = "CampusTray";
            using (var res = (HttpWebResponse)req.GetResponse())
            using (var src = res.GetResponseStream())
            using (var dst = File.Create(fresh)) src.CopyTo(dst);
            // Only a Windows program that says it is newer than this one; anything else is thrown away.
            Version got = null;
            try { got = Parse(FileVersionInfo.GetVersionInfo(fresh).FileVersion); } catch (Exception) { }
            byte[] head = new byte[2];
            using (var f = File.OpenRead(fresh)) f.Read(head, 0, 2);
            if (head[0] != 'M' || head[1] != 'Z' || got == null || got <= Current)
            {
                File.Delete(fresh);
                return false;
            }
            CleanUp();
            File.Move(exe, Old);                    // Windows lets a running program be renamed, not overwritten
            try { File.Move(fresh, exe); }
            catch (Exception) { File.Move(Old, exe); throw; }
            return true;
        }
    }

    // ------------------------------------------------------------------ the school server
    public class ApiError : Exception
    {
        public int Status;
        public ApiError(int status, string message) : base(message) { Status = status; }
    }

    public static class Api
    {
        public static Dictionary<string, object> Call(string server, string token, string path, Dictionary<string, object> body)
        {
            return Call(server, token, path, body, 10000, 20000000);
        }

        /// The longer form is for the calls that carry a file: more time, and room for the base64 text in the JSON.
        public static Dictionary<string, object> Call(string server, string token, string path, Dictionary<string, object> body, int timeout, int maxJson)
        {
            var json = new JavaScriptSerializer { MaxJsonLength = maxJson };
            var req = Request(server, token, path, timeout);
            if (body != null)
            {
                req.Method = "POST";
                req.ContentType = "application/json";
                req.Headers["Origin"] = server;
            }
            try
            {
                if (body != null)
                {
                    byte[] raw = Encoding.UTF8.GetBytes(json.Serialize(body));
                    using (var s = req.GetRequestStream()) s.Write(raw, 0, raw.Length);
                }
                using (var res = req.GetResponse()) return Parse(json, res);
            }
            catch (WebException e) { throw Refused(json, e); }
            catch (IOException) { throw new ApiError(0, Lost); }
        }

        /// A file from the school server, whole or not at all.
        public static byte[] Download(string server, string token, string path)
        {
            var req = Request(server, token, path, 60000);
            try
            {
                using (var res = (HttpWebResponse)req.GetResponse())
                {
                    if (res.StatusCode != HttpStatusCode.OK) throw new ApiError((int)res.StatusCode, "서버가 파일을 주지 않았습니다.");
                    using (var src = res.GetResponseStream())
                    using (var all = new MemoryStream())
                    {
                        src.CopyTo(all);
                        if (res.ContentLength >= 0 && all.Length != res.ContentLength) throw new ApiError(0, Lost);
                        return all.ToArray();
                    }
                }
            }
            catch (WebException e) { throw Refused(new JavaScriptSerializer(), e); }
            catch (IOException) { throw new ApiError(0, Lost); }
        }

        const string Lost = "학교 서버와 연결이 끊겼습니다. 다시 시도해 주세요.";

        static HttpWebRequest Request(string server, string token, string path, int timeout)
        {
            var req = (HttpWebRequest)WebRequest.Create(server + path);
            req.Proxy = null;                                   // the server is inside the school; never through a proxy
            req.Timeout = req.ReadWriteTimeout = timeout;
            req.AllowAutoRedirect = false;
            req.UserAgent = "CampusTray";
            if (token != "") req.Headers["Authorization"] = "Bearer " + token;
            return req;
        }

        static ApiError Refused(JavaScriptSerializer json, WebException e)
        {
            var res = e.Response as HttpWebResponse;
            if (res == null) return new ApiError(0, "학교 서버에 연결할 수 없습니다. 학교 네트워크에 연결되어 있는지 확인해 주세요.");
            using (res)
            {
                Dictionary<string, object> o = null;
                try { o = Parse(json, res); } catch (ApiError) { } catch (IOException) { }
                return new ApiError((int)res.StatusCode, o != null && o.ContainsKey("error") ? Convert.ToString(o["error"]) : "서버가 요청을 처리하지 못했습니다.");
            }
        }

        static Dictionary<string, object> Parse(JavaScriptSerializer json, WebResponse res)
        {
            using (var r = new StreamReader(res.GetResponseStream(), Encoding.UTF8))
            {
                try { return json.Deserialize<Dictionary<string, object>>(r.ReadToEnd()); }
                catch (Exception) { throw new ApiError(0, "CampusView 서버의 응답이 아닙니다. 주소를 확인해 주세요."); }
            }
        }

        public static Task<Dictionary<string, object>> Send(string path, Dictionary<string, object> body)
        {
            string server = Config.Server, token = Config.Token;
            return Task.Run(() => Call(server, token, path, body));
        }
    }

    // ------------------------------------------------------------------ what the server told us
    public class Person { public string Id, Name, Dept, Subject; public bool Done, Seen; }

    public class Item
    {
        public string Key, Id, Title, Note, Date, Time, DateText, When, Owner;
        public bool Own, Receiving, Done, Closed, Over, Acked, News;
        public int Total, DoneCount;
        public List<string> Leads = new List<string>();
        public List<Person> People = new List<Person>();
    }

    public class View
    {
        public string Me = "", Name = "";
        public List<Item> Alerts = new List<Item>(), Items = new List<Item>();
        public List<Person> People = new List<Person>();

        static string Str(IDictionary<string, object> d, string k) { object v; return d.TryGetValue(k, out v) && v != null ? Convert.ToString(v) : ""; }
        static bool Yes(IDictionary<string, object> d, string k) { object v; return d.TryGetValue(k, out v) && v is bool && (bool)v; }
        static int Num(IDictionary<string, object> d, string k) { object v; return d.TryGetValue(k, out v) && v is int ? (int)v : 0; }
        static IEnumerable<IDictionary<string, object>> Rows(IDictionary<string, object> d, string k)
        {
            object v;
            return d.TryGetValue(k, out v) && v is IEnumerable ? ((IEnumerable)v).OfType<IDictionary<string, object>>() : Enumerable.Empty<IDictionary<string, object>>();
        }
        static Person ToPerson(IDictionary<string, object> d)
        {
            return new Person { Id = Str(d, "id"), Name = Str(d, "name"), Dept = Str(d, "dept"), Subject = Str(d, "subject"), Done = Yes(d, "done"), Seen = Yes(d, "seen") };
        }
        static Item ToItem(IDictionary<string, object> d)
        {
            var i = new Item
            {
                Key = Str(d, "key"), Id = Str(d, "id"), Title = Str(d, "title"), Note = Str(d, "note"), Date = Str(d, "date"), Time = Str(d, "time"),
                DateText = Str(d, "dateText"), When = Str(d, "when"), Owner = Str(d, "owner"), Own = Yes(d, "own"), Receiving = Yes(d, "receiving"),
                Done = Yes(d, "done"), Closed = Yes(d, "closed"), Over = Yes(d, "over"), News = Yes(d, "news"), Acked = Yes(d, "acked"), Total = Num(d, "total"), DoneCount = Num(d, "doneCount")
            };
            object leads;
            if (d.TryGetValue("leads", out leads) && leads is IEnumerable) i.Leads = ((IEnumerable)leads).OfType<string>().ToList();
            i.People = Rows(d, "people").Select(ToPerson).ToList();
            return i;
        }
        /// The staff list comes with /api/agent/me only; answers to a change keep the one we have.
        public static View From(Dictionary<string, object> d, View old)
        {
            var v = new View { Me = Str(d, "me"), Name = Str(d, "name"), Alerts = Rows(d, "alerts").Select(ToItem).ToList(), Items = Rows(d, "items").Select(ToItem).ToList(), People = Rows(d, "people").Select(ToPerson).ToList() };
            if (v.Me == "" && old != null) { v.Me = old.Me; v.Name = old.Name; v.People = old.People; }
            return v;
        }
    }

    // ------------------------------------------------------------------ look: the same spacing and colours as the web page (docs/UI-GUIDE.md)
    public static class Ui
    {
        public static readonly Color Ink = Color.FromArgb(31, 41, 55), Muted = Color.FromArgb(91, 103, 120), Line = Color.FromArgb(221, 226, 234),
            Back = Color.White, Soft = Color.FromArgb(245, 247, 250), Accent = Color.FromArgb(37, 99, 235), Danger = Color.FromArgb(190, 38, 38);

        public static Font Make(float size, bool bold) { return new Font("맑은 고딕", size, bold ? FontStyle.Bold : FontStyle.Regular, GraphicsUnit.Point); }

        public static void Setup(Form f, string title)
        {
            f.AutoScaleDimensions = new SizeF(96F, 96F);
            f.AutoScaleMode = AutoScaleMode.Dpi;
            f.Font = Make(10F, false);
            f.Text = title;
            f.BackColor = Back;
            f.ForeColor = Ink;
            f.Icon = Icons.App;
            f.StartPosition = FormStartPosition.CenterScreen;
        }

        public static Label Text(string s, float size, bool bold, Color color)
        {
            return new Label { Text = s, AutoSize = true, Font = Make(size, bold), ForeColor = color, Margin = new Padding(0), UseMnemonic = false };
        }

        public static Button Button(string s, bool primary, EventHandler click)
        {
            var b = new Button { Text = s, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink, FlatStyle = FlatStyle.Flat, Padding = new Padding(8, 3, 8, 3), Margin = new Padding(0, 0, 8, 0), MinimumSize = new Size(64, 34), UseMnemonic = false };
            b.FlatAppearance.BorderColor = primary ? Accent : Line;
            b.BackColor = primary ? Accent : Back;
            b.ForeColor = primary ? Color.White : Ink;
            b.Click += click;
            return b;
        }

        public static TableLayoutPanel Stack(int padding)
        {
            var t = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 1, Padding = new Padding(padding), AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink, Margin = new Padding(0) };
            t.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100F));
            return t;
        }

        public static FlowLayoutPanel Row(params Control[] items)
        {
            var f = new FlowLayoutPanel { AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink, WrapContents = true, Margin = new Padding(0), Anchor = AnchorStyles.Left | AnchorStyles.Right };
            f.Controls.AddRange(items);
            return f;
        }

        public static void Error(IWin32Window owner, string s) { MessageBox.Show(owner, s, "CampusView 알림", MessageBoxButtons.OK, MessageBoxIcon.Warning); }
        public static bool Ask(IWin32Window owner, string s) { return MessageBox.Show(owner, s, "CampusView 알림", MessageBoxButtons.OKCancel, MessageBoxIcon.Question) == DialogResult.OK; }
    }

    public static class Icons
    {
        static Icon app;
        public static Icon App { get { return app ?? (app = Draw(32, 0, true)); } }

        /// A bell on a blue tile; grey while the server cannot be reached; a red dot with the number of new alerts.
        public static Icon Draw(int size, int count, bool online)
        {
            using (var bmp = new Bitmap(size, size))
            using (var g = Graphics.FromImage(bmp))
            {
                g.SmoothingMode = SmoothingMode.AntiAlias;
                g.TextRenderingHint = System.Drawing.Text.TextRenderingHint.AntiAliasGridFit;
                float u = size / 32F;
                using (var path = new GraphicsPath())
                using (var back = new SolidBrush(online ? Ui.Accent : Color.FromArgb(130, 138, 150)))
                {
                    float r = 14 * u, e = size - 1;
                    path.AddArc(0, 0, r, r, 180, 90); path.AddArc(e - r, 0, r, r, 270, 90);
                    path.AddArc(e - r, e - r, r, r, 0, 90); path.AddArc(0, e - r, r, r, 90, 90);
                    path.CloseFigure();
                    g.FillPath(back, path);
                }
                using (var bell = new GraphicsPath())
                {
                    bell.AddArc(9 * u, 6 * u, 14 * u, 14 * u, 180, 180);
                    bell.AddLine(23 * u, 19 * u, 25.5F * u, 23 * u);
                    bell.AddLine(6.5F * u, 23 * u, 9 * u, 19 * u);
                    bell.CloseFigure();
                    g.FillPath(Brushes.White, bell);
                    g.FillEllipse(Brushes.White, 13.5F * u, 22.5F * u, 5 * u, 5 * u);
                }
                if (count > 0)
                {
                    float d = 19 * u;
                    g.FillEllipse(Brushes.White, size - d - 0.5F, -0.5F, d + 1, d + 1);
                    using (var red = new SolidBrush(Color.FromArgb(220, 38, 38))) g.FillEllipse(red, size - d + u, u, d - 2 * u, d - 2 * u);
                    using (var f = new Font("Segoe UI", 12 * u, FontStyle.Bold, GraphicsUnit.Pixel))
                    using (var sf = new StringFormat { Alignment = StringAlignment.Center, LineAlignment = StringAlignment.Center })
                        g.DrawString(count > 9 ? "9+" : count.ToString(), f, Brushes.White, new RectangleF(size - d - 3 * u, 0, d + 6 * u, d), sf);
                }
                IntPtr h = bmp.GetHicon();
                try { using (var tmp = Icon.FromHandle(h)) return (Icon)tmp.Clone(); } finally { DestroyIcon(h); }
            }
        }
        [DllImport("user32.dll")] static extern bool DestroyIcon(IntPtr h);
    }

    // ------------------------------------------------------------------ the tray icon and its minute-by-minute check
    public class Tray : ApplicationContext
    {
        readonly NotifyIcon icon = new NotifyIcon();
        readonly System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer { Interval = 60000 };
        readonly System.Windows.Forms.Timer updates = new System.Windows.Forms.Timer { Interval = 3 * 60000 };
        bool updating;
        readonly Control ui = new Control();
        readonly Dictionary<string, DateTime> snoozed = new Dictionary<string, DateTime>();
        readonly ToolStripMenuItem startup = new ToolStripMenuItem("Windows를 켤 때 자동으로 시작");
        public View View = new View();
        AlertWindow alert;
        ListForm list;
        ConnectForm connect;
        SubmitForm submit;
        CollectForm collect;
        PcForm pc;
        DateTime pcSent = DateTime.MinValue;
        bool busy, offlineTold, online = true;

        public Tray(EventWaitHandle show, EventWaitHandle quit)
        {
            ui.CreateControl();
            IntPtr force = ui.Handle;
            Config.Load();
            var menu = new ContextMenuStrip { Font = Ui.Make(9.5F, false) };
            menu.Items.Add("기한 목록 열기", null, delegate { OpenList(); }).Font = Ui.Make(9.5F, true);
            menu.Items.Add("새 기한 만들기", null, delegate { if (NeedConnection()) OpenEdit(null); });
            menu.Items.Add("연수 이수증 제출", null, delegate { OpenSubmit(); });
            menu.Items.Add("이수증 취합하기", null, delegate { OpenCollect(); });
            menu.Items.Add("이 PC 등록", null, delegate { OpenPc(); });
            menu.Items.Add("CampusView 열기", null, delegate { if (NeedConnection()) Process.Start(Config.Server + "/"); });
            menu.Items.Add(new ToolStripSeparator());
            startup.Click += delegate { SetStartup(!Startup.On); };
            menu.Items.Add(startup);
            menu.Items.Add("연결 바꾸기", null, delegate { OpenConnect(); });
            menu.Items.Add("이 PC 연결 끊기", null, delegate { Disconnect(); });
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("새 버전 확인 (지금 " + (Updater.Current == null ? "개발용" : BuildInfo.Version) + ")", null, delegate { CheckUpdate(true); });
            menu.Items.Add("끝내기", null, delegate { Quit(); });
            menu.Opening += delegate { startup.Checked = Startup.On; };
            icon.ContextMenuStrip = menu;
            icon.DoubleClick += delegate { OpenList(); };
            Repaint();
            icon.Visible = true;
            timer.Tick += delegate { Check(); };
            timer.Start();
            Updater.CleanUp();
            updates.Tick += delegate { updates.Interval = 6 * 3600 * 1000; CheckUpdate(false); };
            updates.Start();
            if (Program.Updated) icon.ShowBalloonTip(6000, "CampusView 알림", "새 버전 " + BuildInfo.Version + "(으)로 바뀌었습니다.", ToolTipIcon.Info);
            SystemEvents.PowerModeChanged += Resumed;
            ThreadPool.RegisterWaitForSingleObject(show, delegate { ui.BeginInvoke((Action)OpenList); }, null, -1, false);
            ThreadPool.RegisterWaitForSingleObject(quit, delegate { ui.BeginInvoke((Action)Quit); }, null, -1, true);
            if (Startup.On) try { Startup.Copy(); } catch (Exception) { }          // a newer copy was started by hand
            if (Config.Connected) Check(); else ui.BeginInvoke((Action)OpenConnect);
        }

        void Resumed(object s, PowerModeChangedEventArgs e) { if (e.Mode == PowerModes.Resume) ui.BeginInvoke((Action)Check); }

        async void CheckUpdate(bool asked)
        {
            if (updating) return;
            if (!Config.Connected) { if (asked) OpenConnect(); return; }
            updating = true;
            string server = Config.Server, error = null;
            bool ready = false;
            try { ready = await Task.Run(() => Updater.Fetch(server)); }
            catch (Exception e) { error = e is ApiError ? e.Message : "새 버전을 받지 못했습니다. " + e.Message; }
            finally { updating = false; }
            if (ready)
            {
                var args = new List<string>(Program.Args.Where(a => a != "--updated")) { "--updated" };
                Process.Start(Application.ExecutablePath, string.Join(" ", args.Select(a => "\"" + a + "\"")));
                Quit();
            }
            else if (asked)
                icon.ShowBalloonTip(6000, "CampusView 알림", error ?? (Updater.Current == null ? "개발용 프로그램이라 스스로 바꾸지 않습니다." : "지금 쓰는 " + BuildInfo.Version + "이(가) 최신입니다."), error == null ? ToolTipIcon.Info : ToolTipIcon.Warning);
        }

        void Quit()
        {
            SystemEvents.PowerModeChanged -= Resumed;
            updates.Stop();
            timer.Stop();
            icon.Visible = false;
            icon.Dispose();
            ExitThread();
        }

        bool NeedConnection()
        {
            if (Config.Connected) return true;
            OpenConnect();
            return false;
        }

        void SetStartup(bool on)
        {
            try { Startup.Set(on); } catch (Exception e) { Ui.Error(null, "자동 시작을 바꾸지 못했습니다.\n" + e.Message); }
        }

        internal async void Check()
        {
            if (busy || !Config.Connected) return;
            busy = true;
            string token = Config.Token;
            try
            {
                var d = await Api.Send("/api/agent/me", null);
                if (token != Config.Token) return;                              // connected to another account meanwhile
                online = true; offlineTold = false;
                Apply(View.From(d, View));
                RefreshPc();
            }
            catch (ApiError e)
            {
                if (token != Config.Token) return;
                if (e.Status == 401)
                {
                    Config.Clear();
                    CloseTraining();
                    View = new View();
                    Apply(View);
                    icon.ShowBalloonTip(10000, "연결이 끊어졌습니다", e.Message, ToolTipIcon.Warning);
                }
                else online = false;
                Repaint();
                if (!online && !offlineTold && list != null) { offlineTold = true; list.Status(e.Message); }
            }
            finally { busy = false; }
        }

        /// The ledger's facts about this PC, once a day; a failure waits for the next day, the alerts matter more.
        async void RefreshPc()
        {
            if (DateTime.Now - pcSent < TimeSpan.FromHours(24)) return;
            pcSent = DateTime.Now;
            try { await PcInfo.Refresh(); } catch (Exception) { }
        }

        /// New data from the server, whoever asked for it.
        public void Apply(View v)
        {
            View = v;
            Repaint();
            if (list != null) list.Fill(v);
            ShowAlerts();
        }

        void Repaint()
        {
            int n = View.Alerts.Count(a => !a.Acked);
            var old = icon.Icon;
            icon.Icon = Icons.Draw(SystemInformation.SmallIconSize.Width * 2, n, Config.Connected && online);
            if (old != null) old.Dispose();
            icon.Text = !Config.Connected ? "CampusView 알림: 연결이 필요합니다" : !online ? "CampusView 알림: 서버에 연결하는 중" : n > 0 ? "CampusView 알림: 확인할 기한 " + n + "개" : "CampusView 알림: " + View.Name + " 선생님";
        }

        void ShowAlerts()
        {
            var now = DateTime.Now;
            var due = View.Alerts.Where(a => !a.Acked && !(snoozed.ContainsKey(a.Key) && snoozed[a.Key] > now)).ToList();
            if (alert != null && alert.Same(due)) return;
            // A classroom PC is often on the projector: wait while something fills the screen.
            if (due.Count > 0 && FullScreen()) return;
            if (alert != null) { var gone = alert; alert = null; gone.Close(); }
            if (due.Count == 0) return;
            alert = new AlertWindow(due);
            alert.Later += delegate
            {
                foreach (var a in due) snoozed[a.Key] = DateTime.Now.AddMinutes(10);
                ShowAlerts();
            };
            alert.Ack += delegate(List<Item> items) { Change(alert, "ack", new Dictionary<string, object> { { "keys", items.Select(i => i.Key).ToArray() } }); };
            alert.Done += delegate(Item i) { Change(alert, "done", new Dictionary<string, object> { { "id", i.Id } }); };
            alert.Open += delegate { OpenList(); };
            alert.Show();
        }

        [DllImport("shell32.dll")] static extern int SHQueryUserNotificationState(out int state);
        static bool FullScreen()
        {
            int s;
            try { return SHQueryUserNotificationState(out s) == 0 && (s == 2 || s == 3 || s == 4); } catch (Exception) { return false; }
        }

        /// Sends one change and shows what the server answers. Returns whether it went through.
        public async Task<bool> Change(Form owner, string action, Dictionary<string, object> body)
        {
            if (owner != null) owner.Enabled = false;
            try
            {
                var d = await Api.Send("/api/agent/" + action, body);
                if (owner != null && !owner.IsDisposed) owner.Enabled = true;
                Apply(View.From(d, View));
                return true;
            }
            catch (ApiError e)
            {
                if (owner != null && !owner.IsDisposed) owner.Enabled = true;
                Ui.Error(owner, e.Message);
                if (e.Status == 401 || e.Status == 404) Check();
                return false;
            }
        }

        void OpenList()
        {
            if (!NeedConnection()) return;
            if (list == null)
            {
                list = new ListForm(this);
                list.FormClosed += delegate { list = null; };
                list.Fill(View);
                list.Show();
            }
            if (list.WindowState == FormWindowState.Minimized) list.WindowState = FormWindowState.Normal;
            list.Activate();
            Check();
        }

        public void OpenEdit(Item item)
        {
            var f = new EditForm(this, item);
            if (list != null && list.Visible) f.Show(list); else f.Show();
            f.Activate();
        }

        void OpenConnect()
        {
            if (connect == null)
            {
                connect = new ConnectForm();
                connect.FormClosed += delegate { connect = null; };
                connect.Connected += delegate(bool auto)
                {
                    SetStartup(auto);
                    CloseTraining();                                   // they showed the earlier account
                    View = new View();
                    online = true;
                    Repaint();
                    icon.ShowBalloonTip(6000, Config.Name + " 선생님, 연결되었습니다", "기한이 다가오거나 시간표가 바뀌면 화면 오른쪽 아래에 알려 드립니다. 학교 PC라면 메뉴의 [이 PC 등록]도 해 주세요.", ToolTipIcon.Info);
                    pcSent = DateTime.MinValue;
                    busy = false;
                    OpenList();
                };
                connect.Show();
            }
            connect.Activate();
        }

        async void Disconnect()
        {
            if (!Config.Connected || !Ui.Ask(null, "이 PC에서 기한 알림을 그만 받을까요?\n만든 기한은 CampusView에 그대로 남습니다.")) return;
            try { await Api.Send("/api/agent/disconnect", new Dictionary<string, object>()); } catch (ApiError) { }
            Config.Clear();
            if (list != null) list.Close();
            CloseTraining();
            Apply(new View());
        }

        void OpenSubmit()
        {
            if (!NeedConnection()) return;
            if (submit == null)
            {
                submit = new SubmitForm(this);
                submit.FormClosed += delegate { submit = null; };
                submit.Show();
            }
            if (submit.WindowState == FormWindowState.Minimized) submit.WindowState = FormWindowState.Normal;
            submit.Activate();
        }

        void OpenCollect()
        {
            if (!NeedConnection()) return;
            if (collect == null)
            {
                collect = new CollectForm(this);
                collect.FormClosed += delegate { collect = null; };
                collect.Show();
            }
            if (collect.WindowState == FormWindowState.Minimized) collect.WindowState = FormWindowState.Normal;
            collect.Activate();
        }

        void OpenPc()
        {
            if (!NeedConnection()) return;
            if (pc == null)
            {
                pc = new PcForm();
                pc.FormClosed += delegate { pc = null; };
                pc.Show();
            }
            pc.Activate();
        }

        /// The windows that show one account's data.
        void CloseTraining()
        {
            if (pc != null) pc.Close();
            if (submit != null) submit.Close();
            if (collect != null) collect.Close();
        }
    }

    // ------------------------------------------------------------------ the window at the bottom right
    public class AlertWindow : Form
    {
        const int Most = 4;
        readonly List<string> shown;
        public event Action Later, Open;
        public event Action<List<Item>> Ack;
        public event Action<Item> Done;

        protected override bool ShowWithoutActivation { get { return true; } }
        protected override CreateParams CreateParams { get { var p = base.CreateParams; p.ExStyle |= 0x08000000 | 0x80; return p; } }   // no focus, not in Alt+Tab

        public bool Same(List<Item> due) { return shown.SequenceEqual(due.Select(Print)); }
        static string Print(Item a) { return a.Key + a.When + a.Title + a.Note; }

        public AlertWindow(List<Item> due)
        {
            shown = due.Select(Print).ToList();
            Ui.Setup(this, "CampusView 기한 알림");
            FormBorderStyle = FormBorderStyle.None;
            StartPosition = FormStartPosition.Manual;
            ShowInTaskbar = false;
            TopMost = true;
            AutoSize = true;
            AutoSizeMode = AutoSizeMode.GrowAndShrink;
            BackColor = Ui.Accent;
            Padding = new Padding(1);
            SuspendLayout();
            var body = Ui.Stack(16);
            body.BackColor = Ui.Back;
            body.MinimumSize = new Size(372, 0);
            body.Controls.Add(Ui.Text(due.Any(a => a.News) ? "새 알림 " + due.Count + "개" : "다가온 기한 " + due.Count + "개", 10F, true, Ui.Accent));
            foreach (var a in due.Take(Most)) body.Controls.Add(Card(a));
            if (due.Count > Most) body.Controls.Add(Note("외 " + (due.Count - Most) + "개는 목록에서 볼 수 있습니다."));
            var foot = Ui.Row(Ui.Button("모두 확인", true, delegate { Ack(due); }), Ui.Button("10분 뒤 다시", false, delegate { Later(); }), Ui.Button("목록", false, delegate { Open(); }));
            foot.Margin = new Padding(0, 12, 0, 0);
            body.Controls.Add(foot);
            Controls.Add(body);
            ResumeLayout(false);
            PerformAutoScale();
            PerformLayout();
        }

        static Label Note(string s)
        {
            var l = Ui.Text(s, 9F, false, Ui.Muted);
            l.Margin = new Padding(0, 8, 0, 0);
            return l;
        }

        Control Card(Item a)
        {
            var t = new TableLayoutPanel { AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink, ColumnCount = 2, Margin = new Padding(0, 12, 0, 0), Padding = new Padding(12), BackColor = Ui.Soft, Anchor = AnchorStyles.Left | AnchorStyles.Right };
            t.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100F));
            t.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            var left = Ui.Stack(0);
            var title = Ui.Text(a.Title, 11F, true, Ui.Ink);
            title.MaximumSize = new Size(230, 0);
            left.Controls.Add(title);
            var when = Ui.Text(a.When + "  ·  " + a.DateText, 9.5F, true, a.Over ? Ui.Danger : Ui.Accent);
            when.Margin = new Padding(0, 4, 0, 0);
            left.Controls.Add(when);
            string from = a.News ? "" : a.Own ? "내가 만든 기한" : a.Owner + " 선생님이 보냄";
            int most = a.News ? 400 : 80;                     // news is read here; a deadline's note is in the list
            string note = a.Note.Length > most ? a.Note.Substring(0, most) + "…" : a.Note;
            var more = Ui.Text(from == "" || note == "" ? from + note : from + "\n" + note, 9F, false, Ui.Muted);
            more.MaximumSize = new Size(230, 0);
            more.Margin = new Padding(0, 4, 0, 0);
            left.Controls.Add(more);
            t.Controls.Add(left, 0, 0);
            var done = a.News ? Ui.Button("확인", false, delegate { Ack(new List<Item> { a }); }) : Ui.Button("완료", false, delegate { Done(a); });
            done.Margin = new Padding(8, 0, 0, 0);
            t.Controls.Add(done, 1, 0);
            return t;
        }

        protected override void OnLayout(LayoutEventArgs e)
        {
            base.OnLayout(e);
            var area = Screen.PrimaryScreen.WorkingArea;
            Location = new Point(area.Right - Width - 16, area.Bottom - Height - 16);
        }
    }

    // ------------------------------------------------------------------ connect
    public class ConnectForm : Form
    {
        readonly TextBox address = new TextBox { Anchor = AnchorStyles.Left | AnchorStyles.Right, Margin = new Padding(0, 4, 0, 12) };
        readonly TextBox code = new TextBox { Anchor = AnchorStyles.Left | AnchorStyles.Right, Margin = new Padding(0, 4, 0, 12), CharacterCasing = CharacterCasing.Upper };
        readonly CheckBox auto = new CheckBox { Text = "Windows를 켤 때 자동으로 시작", AutoSize = true, Checked = true, Margin = new Padding(0, 0, 0, 16) };
        public event Action<bool> Connected;

        public ConnectForm()
        {
            Ui.Setup(this, "CampusView 알림 연결");
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = MinimizeBox = false;
            AutoSize = true;
            AutoSizeMode = AutoSizeMode.GrowAndShrink;
            SuspendLayout();
            var t = Ui.Stack(24);
            t.MinimumSize = new Size(460, 0);
            t.Controls.Add(Ui.Text("CampusView와 연결하기", 14F, true, Ui.Ink));
            var how = Ui.Text("CampusView에 교직원으로 로그인한 뒤 「기한 알림 › 내 PC에서 알림 받기」에서\n[연결 번호 받기]를 누르고, 나온 글자를 아래에 붙여 넣으세요.", 9.5F, false, Ui.Muted);
            how.Margin = new Padding(0, 8, 0, 16);
            t.Controls.Add(how);
            t.Controls.Add(Ui.Text("CampusView 주소 (번호까지 한 번에 붙여 넣어도 됩니다)", 9.5F, true, Ui.Ink));
            t.Controls.Add(address);
            t.Controls.Add(Ui.Text("연결 번호 8자리", 9.5F, true, Ui.Ink));
            t.Controls.Add(code);
            t.Controls.Add(auto);
            var ok = Ui.Button("연결", true, Connect);
            t.Controls.Add(Ui.Row(ok, Ui.Button("취소", false, delegate { Close(); })));
            AcceptButton = ok;
            Controls.Add(t);
            address.Text = Config.Server;
            address.TextChanged += delegate { Split(); };
            ResumeLayout(false);
            PerformAutoScale();
            PerformLayout();
        }

        /// "http://192.168.0.10:8766#ABCD2345" fills both boxes.
        void Split()
        {
            var m = Regex.Match(address.Text.Trim(), @"^(.+)#([0-9A-Za-z-]{8,9})$");
            if (!m.Success) return;
            code.Text = m.Groups[2].Value;
            address.Text = m.Groups[1].Value;
        }

        /// http(s)://이름[:포트]. 한글 이름은 브라우저처럼 xn-- 표기로 바꿉니다(HTTP 머리글에는 영문만 실립니다). 만들 수 없으면 null.
        public static string Origin(string text)
        {
            text = text.Trim();
            if (text == "") return null;
            Uri u;
            if (!Regex.IsMatch(text, "^https?://", RegexOptions.IgnoreCase)) text = "http://" + text;
            try
            {
                if (!Uri.TryCreate(text, UriKind.Absolute, out u) || u.Host == "") return null;
                string host = u.Host;                                   // an IPv6 address keeps its brackets
                if (u.HostNameType != UriHostNameType.IPv6)
                {
                    host = new System.Globalization.IdnMapping().GetAscii(host.TrimEnd('.')).ToLowerInvariant();
                    if (!Regex.IsMatch(host, @"^[a-z0-9_.\-]+$")) return null;
                }
                return u.Scheme + "://" + host + (u.IsDefaultPort ? "" : ":" + u.Port);
            }
            catch (ArgumentException) { return null; }
            catch (UriFormatException) { return null; }
        }

        async void Connect(object sender, EventArgs e)
        {
            string server = Origin(address.Text), number = code.Text.Trim();
            if (address.Text.Trim() == "" || number == "") { Ui.Error(this, "주소와 연결 번호를 모두 넣어 주세요."); return; }
            if (server == null) { Ui.Error(this, "주소를 알아볼 수 없습니다.\nCampusView에서 [복사]한 글자를 그대로 붙여 넣거나, http://192.168.0.10:8766 처럼 적어 주세요."); return; }
            Enabled = false;
            try
            {
                var body = new Dictionary<string, object> { { "code", number }, { "name", Environment.MachineName.Length > 40 ? Environment.MachineName.Substring(0, 40) : Environment.MachineName } };
                var d = await Task.Run(() => Api.Call(server, "", "/api/agent/connect", body));
                Config.Server = server;
                Config.Token = Convert.ToString(d["token"]);
                Config.Name = Convert.ToString(d["name"]);
                Config.Save();
                bool start = auto.Checked;
                Close();
                Connected(start);
            }
            catch (ApiError x) { Enabled = true; Ui.Error(this, x.Message); }
        }
    }

    // ------------------------------------------------------------------ the list
    public class ListForm : Form
    {
        readonly Tray tray;
        readonly ListView rows = new ListView { View = System.Windows.Forms.View.Details, FullRowSelect = true, HideSelection = false, MultiSelect = false, Dock = DockStyle.Fill, BorderStyle = BorderStyle.FixedSingle, ShowItemToolTips = true, Margin = new Padding(0, 0, 0, 12) };
        readonly ComboBox filter = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList, Width = 170, Margin = new Padding(0, 3, 8, 0) };
        readonly Label status = Ui.Text("", 9F, false, Ui.Muted);
        readonly Label detail = Ui.Text(" ", 9.5F, false, Ui.Ink);
        readonly Button done, edit, remove;
        View view = new View();

        public ListForm(Tray owner)
        {
            tray = owner;
            Ui.Setup(this, "CampusView 기한 알림");
            ClientSize = new Size(760, 520);
            MinimumSize = new Size(640, 400);
            SuspendLayout();
            var t = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 1, Padding = new Padding(16), Margin = new Padding(0) };
            t.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100F));
            t.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            t.RowStyles.Add(new RowStyle(SizeType.Percent, 100F));
            t.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            t.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            filter.Items.AddRange(new object[] { "해야 할 기한", "내가 만든 기한", "모두 보기" });
            filter.SelectedIndex = 0;
            filter.SelectedIndexChanged += delegate { Fill(view); };
            var head = Ui.Row(Ui.Button("새 기한", true, delegate { tray.OpenEdit(null); }), filter, status);
            head.Margin = new Padding(0, 0, 0, 12);
            status.Margin = new Padding(4, 8, 0, 0);
            t.Controls.Add(head, 0, 0);
            rows.Columns.Add("남은 때", 90);
            rows.Columns.Add("제목", 290);
            rows.Columns.Add("기한", 140);
            rows.Columns.Add("보낸 사람", 90);
            rows.Columns.Add("완료", 80);
            rows.SelectedIndexChanged += delegate { Pick(); };
            rows.DoubleClick += delegate { if (Current != null && Current.Own) tray.OpenEdit(Current); };
            t.Controls.Add(rows, 0, 1);
            detail.MaximumSize = new Size(700, 80);
            detail.Margin = new Padding(0, 0, 0, 12);
            t.Controls.Add(detail, 0, 2);
            done = Ui.Button("완료", true, delegate { var i = Current; if (i != null) tray.Change(this, "done", new Dictionary<string, object> { { "id", i.Id }, { "done", !i.Done } }); });
            edit = Ui.Button("고치기", false, delegate { if (Current != null) tray.OpenEdit(Current); });
            remove = Ui.Button("지우기", false, delegate
            {
                var i = Current;
                if (i != null && Ui.Ask(this, "「" + i.Title + "」 기한을 지울까요?\n받은 선생님들의 목록에서도 사라지며 되돌릴 수 없습니다.")) tray.Change(this, "delete", new Dictionary<string, object> { { "id", i.Id } });
            });
            t.Controls.Add(Ui.Row(done, edit, remove), 0, 3);
            Controls.Add(t);
            ResumeLayout(false);
            PerformAutoScale();
            PerformLayout();
            Pick();
        }

        Item Current { get { return rows.SelectedItems.Count == 1 ? (Item)rows.SelectedItems[0].Tag : null; } }
        public void Status(string s) { status.Text = s; }

        public void Fill(View v)
        {
            view = v;
            string keep = Current == null ? null : Current.Id;
            var pick = v.Items.Where(i => filter.SelectedIndex == 2 || (filter.SelectedIndex == 1 ? i.Own : i.Receiving && !i.Done && !i.Closed));
            rows.BeginUpdate();
            rows.Items.Clear();
            foreach (var i in pick)
            {
                var r = new ListViewItem(i.Done || i.Closed ? "끝남" : i.When) { Tag = i, ToolTipText = i.Note };
                r.SubItems.AddRange(new[] { i.Title, i.DateText, i.Own ? "나" : i.Owner, i.DoneCount + "/" + i.Total + "명" });
                if (i.Done || i.Closed) r.ForeColor = Ui.Muted; else if (i.Over) r.ForeColor = Ui.Danger;
                rows.Items.Add(r);
                if (i.Id == keep) r.Selected = true;
            }
            rows.EndUpdate();
            status.Text = rows.Items.Count == 0 ? (filter.SelectedIndex == 0 ? "지금 해야 할 기한이 없습니다." : "기한이 없습니다.") : rows.Items.Count + "개";
            Pick();
        }

        void Pick()
        {
            var i = Current;
            done.Enabled = i != null && i.Receiving;
            done.BackColor = done.FlatAppearance.BorderColor = done.Enabled ? Ui.Accent : Ui.Line;
            done.Text = i != null && i.Done ? "완료 취소" : "완료";
            edit.Enabled = remove.Enabled = i != null && i.Own;
            if (i == null) { detail.Text = "기한을 고르면 내용이 보입니다."; return; }
            string waiting = string.Join(", ", i.People.Where(p => !p.Done).Select(p => p.Name));
            detail.Text = (i.Note == "" ? "적어 둔 내용이 없습니다." : i.Note) + (i.Own && waiting != "" ? "\n아직 완료하지 않은 선생님: " + waiting : "");
        }
    }

    // ------------------------------------------------------------------ make or change one deadline
    public class EditForm : Form
    {
        static readonly string[,] Leads = { { "d7", "7일 전" }, { "d3", "3일 전" }, { "d1", "하루 전" }, { "d0", "당일 아침" }, { "m180", "3시간 전" }, { "m60", "1시간 전" }, { "m10", "10분 전" } };
        readonly Tray tray;
        readonly Item item;
        readonly TextBox title = new TextBox { MaxLength = 80, Anchor = AnchorStyles.Left | AnchorStyles.Right, Margin = new Padding(0, 4, 0, 12) };
        readonly TextBox note = new TextBox { MaxLength = 500, Multiline = true, Height = 56, ScrollBars = ScrollBars.Vertical, Anchor = AnchorStyles.Left | AnchorStyles.Right, Margin = new Padding(0, 4, 0, 12) };
        readonly DateTimePicker date = new DateTimePicker { Format = DateTimePickerFormat.Custom, CustomFormat = "yyyy년 M월 d일 (ddd)", Width = 190, Margin = new Padding(0, 0, 12, 0) };
        readonly CheckBox timed = new CheckBox { Text = "시각도 정하기", AutoSize = true, Margin = new Padding(0, 4, 8, 0) };
        readonly DateTimePicker time = new DateTimePicker { Format = DateTimePickerFormat.Custom, CustomFormat = "HH:mm", ShowUpDown = true, Width = 80, Margin = new Padding(0), Enabled = false };
        readonly Dictionary<string, CheckBox> leads = new Dictionary<string, CheckBox>();
        readonly TextBox search = new TextBox { Width = 190, Margin = new Padding(0, 3, 8, 0) };
        readonly ComboBox dept = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList, Width = 150, Margin = new Padding(0, 3, 8, 0) };
        readonly CheckedListBox people = new CheckedListBox { CheckOnClick = true, Height = 170, IntegralHeight = false, Anchor = AnchorStyles.Left | AnchorStyles.Right, Margin = new Padding(0, 8, 0, 4) };
        readonly Label chosen = Ui.Text("", 9F, false, Ui.Muted);
        readonly HashSet<string> picked = new HashSet<string>();
        readonly List<string> extra = new List<string>();          // moments set on the web that this window has no box for
        List<Person> shown = new List<Person>();
        bool filling;

        public EditForm(Tray owner, Item old)
        {
            tray = owner; item = old;
            Ui.Setup(this, old == null ? "새 기한 만들기" : "기한 고치기");
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = MinimizeBox = false;
            AutoSize = true;
            AutoSizeMode = AutoSizeMode.GrowAndShrink;
            SuspendLayout();
            var t = Ui.Stack(24);
            t.MinimumSize = new Size(680, 0);
            Head(t, "제목"); t.Controls.Add(title);
            Head(t, "내용 (안 적어도 됩니다)"); t.Controls.Add(note);
            Head(t, "기한");
            var when = Ui.Row(date, timed, time); when.Margin = new Padding(0, 4, 0, 12); t.Controls.Add(when);
            Head(t, "언제 알릴까요");
            var boxes = Ui.Row(); boxes.Margin = new Padding(0, 4, 0, 12);
            for (int i = 0; i < Leads.GetLength(0); i++)
            {
                var c = new CheckBox { Text = Leads[i, 1], AutoSize = true, Margin = new Padding(0, 0, 12, 0) };
                leads[Leads[i, 0]] = c;
                boxes.Controls.Add(c);
            }
            t.Controls.Add(boxes);
            Head(t, "누구에게 알릴까요");
            dept.Items.Add("모든 부서");
            foreach (var d in tray.View.People.Select(p => p.Dept).Where(d => d != "").Distinct().OrderBy(d => d)) dept.Items.Add(d);
            dept.SelectedIndex = 0;
            t.Controls.Add(Ui.Row(search, dept, Ui.Button("보이는 사람 모두", false, delegate { All(true); }), Ui.Button("모두 빼기", false, delegate { All(false); })));
            t.Controls.Add(people);
            chosen.MaximumSize = new Size(630, 36);
            chosen.Margin = new Padding(0, 0, 0, 16);
            t.Controls.Add(chosen);
            var ok = Ui.Button(old == null ? "만들기" : "저장", true, Save);
            t.Controls.Add(Ui.Row(ok, Ui.Button("취소", false, delegate { Close(); })));
            Controls.Add(t);
            Load0();
            ResumeLayout(false);
            PerformAutoScale();
            PerformLayout();
            // AutoSize measures the rows before they get their width; measure once more with it.
            AutoSize = false;
            ClientSize = t.GetPreferredSize(new Size(t.MinimumSize.Width, 0));
            SendMessage(search.Handle, 0x1501, (IntPtr)1, "이름으로 찾기");
        }

        [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern IntPtr SendMessage(IntPtr h, int msg, IntPtr w, string l);

        static void Head(TableLayoutPanel t, string s) { t.Controls.Add(Ui.Text(s, 9.5F, true, Ui.Ink)); }

        void Load0()
        {
            date.Value = DateTime.Today.AddDays(1);
            time.Value = DateTime.Today.AddHours(16).AddMinutes(30);
            if (item != null)
            {
                title.Text = item.Title; note.Text = item.Note.Replace("\r", "").Replace("\n", "\r\n");
                date.Value = DateTime.ParseExact(item.Date, "yyyy-MM-dd", null);
                if (item.Time != "") { timed.Checked = true; time.Value = DateTime.Today + TimeSpan.Parse(item.Time); }
                foreach (var p in item.People) picked.Add(p.Id);
            }
            foreach (string l in item == null ? new List<string> { "d3", "d1", "d0" } : item.Leads) if (leads.ContainsKey(l)) leads[l].Checked = true; else extra.Add(l);
            timed.CheckedChanged += delegate { Times(); };
            search.TextChanged += delegate { FillPeople(); };
            dept.SelectedIndexChanged += delegate { FillPeople(); };
            people.ItemCheck += delegate(object s, ItemCheckEventArgs e)
            {
                if (filling) return;
                if (e.NewValue == CheckState.Checked) picked.Add(shown[e.Index].Id); else picked.Remove(shown[e.Index].Id);
                Count();
            };
            Times();
            FillPeople();
        }

        void Times()
        {
            time.Enabled = timed.Checked;
            foreach (var l in leads) if (l.Key[0] == 'm') { l.Value.Enabled = timed.Checked; if (!timed.Checked) l.Value.Checked = false; }
        }

        void FillPeople()
        {
            string q = search.Text.Trim();
            shown = tray.View.People.Where(p => (dept.SelectedIndex <= 0 || p.Dept == (string)dept.SelectedItem) && (q == "" || p.Name.Contains(q) || p.Dept.Contains(q))).ToList();
            filling = true;
            people.BeginUpdate();
            people.Items.Clear();
            foreach (var p in shown) people.Items.Add(p.Name + (p.Id == tray.View.Me ? " (나)" : "") + (p.Dept == "" ? "" : "  ·  " + p.Dept) + (p.Subject == "" ? "" : "  ·  " + p.Subject), picked.Contains(p.Id));
            people.EndUpdate();
            filling = false;
            Count();
        }

        void All(bool on)
        {
            if (on) foreach (var p in shown) picked.Add(p.Id); else picked.Clear();
            FillPeople();
        }

        void Count()
        {
            var names = tray.View.People.Where(p => picked.Contains(p.Id)).Select(p => p.Name).ToList();
            chosen.Text = names.Count == 0 ? "아직 고른 선생님이 없습니다." : names.Count + "명: " + string.Join(", ", names.Take(12)) + (names.Count > 12 ? " 외 " + (names.Count - 12) + "명" : "");
        }

        async void Save(object s, EventArgs e)
        {
            var when = leads.Where(l => l.Value.Checked).Select(l => l.Key).Concat(extra.Where(x => timed.Checked || x[0] != 'm')).ToArray();
            var known = new HashSet<string>(tray.View.People.Select(p => p.Id));
            var body = new Dictionary<string, object>
            {
                { "title", title.Text }, { "note", note.Text.Replace("\r\n", "\n") }, { "date", date.Value.ToString("yyyy-MM-dd") },
                { "time", timed.Checked ? time.Value.ToString("HH:mm") : "" }, { "leads", when }, { "people", picked.Where(known.Contains).ToArray() }
            };
            if (item != null) body["id"] = item.Id;
            if (await tray.Change(this, "save", body)) Close();
        }
    }
}
