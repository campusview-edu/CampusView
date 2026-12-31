// CampusView: opens the school server like a program. No console window.
//
// It starts python\python.exe server\server.py from its own folder, waits until the server answers, opens it in an
// Edge app window (or the default browser) and stays beside the clock: [열기], [다른 PC에서 접속 허용], [끄기].
// The server is kept in a job object, so it ends with this program however this program ends. What the server itself
// starts (the update helper) is let out of that job and lives on.
//
// C# 5 and .NET Framework 4 only, so the csc.exe that is part of Windows builds it (build/build-launcher.ps1).
//   CampusView.exe                  start, or only open a window when already started
//   CampusView.exe --quit           end the one started from this folder (installer, uninstaller)
//   CampusView.exe --updated --after <pid> --lan on|off
//                                   taking over from the server an update started (update_install.py), with its access.
//                                   --lan is read with --updated only: otherwise the person at the menu decides.
//   Tests: --port <n>  --browser <program>  --quiet (messages go to the log only)
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("CampusView 현황판")]
[assembly: AssemblyProduct("CampusView")]
[assembly: AssemblyDescription("CampusView 서버를 켜고 화면을 여는 프로그램")]

namespace CampusViewLauncher
{
    static class Program
    {
        public static readonly string Root = Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location);
        public static int Port = 8766;
        public static string Browser;
        public static bool Quiet, Updated;

        [STAThread]
        static void Main(string[] args)
        {
            string lan = null;
            int after = 0;
            bool quit = false;
            for (int i = 0; i < args.Length; i++)
            {
                string value = i + 1 < args.Length ? args[i + 1] : "";
                if (args[i] == "--quit") quit = true;
                else if (args[i] == "--quiet") Quiet = true;
                else if (args[i] == "--updated") Updated = true;
                else if (args[i] == "--lan" && (value == "on" || value == "off")) { lan = value; i++; }
                else if (args[i] == "--browser" && value != "") { Browser = value; i++; }
                else if (args[i] == "--after") { int.TryParse(value, out after); i++; }
                else if (args[i] == "--port") { int n; if (int.TryParse(value, out n) && n > 0 && n < 65536) Port = n; i++; }
            }
            string tag = @"Local\CampusViewServer-" + Name(Root);
            if (after > 0) WaitForEnd(after);
            using (var mutex = new Mutex(false, tag))
            using (var show = new EventWaitHandle(false, EventResetMode.AutoReset, tag + "-show"))
            using (var stop = new EventWaitHandle(false, EventResetMode.AutoReset, tag + "-quit"))
            {
                bool first = Take(mutex, 0);
                if (quit)
                {
                    if (first) { mutex.ReleaseMutex(); return; }
                    stop.Set();
                    if (Take(mutex, 15000)) mutex.ReleaseMutex(); else Environment.ExitCode = 1;
                    return;
                }
                if (!first)
                {
                    if (!Updated) show.Set();
                    return;
                }
                stop.Reset();
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                Application.ThreadException += delegate(object s, ThreadExceptionEventArgs e) { Log.Write("error: " + e.Exception); };
                Application.Run(new Host(show, stop, Updated && lan != null ? (bool?)(lan == "on") : null));
            }
        }

        // One per folder. Not a cryptographic hash: those throw on a PC that enforces the FIPS policy.
        static string Name(string folder)
        {
            ulong hash = 14695981039346656037UL;
            foreach (char ch in folder.ToLowerInvariant()) hash = unchecked((hash ^ ch) * 1099511628211UL);
            return hash.ToString("x16");
        }

        static bool Take(Mutex m, int ms)
        {
            try { return m.WaitOne(ms); } catch (AbandonedMutexException) { return true; }
        }

        static void WaitForEnd(int pid)
        {
            try { using (var p = Process.GetProcessById(pid)) p.WaitForExit(60000); }
            catch (ArgumentException) { }       // already gone
            catch (Exception e) { Log.Write("waiting for " + pid + ": " + e.Message); }
        }
    }

    // runtime\ is kept through updates and uninstalling.
    static class Settings
    {
        static string File_ { get { return Path.Combine(Program.Root, @"runtime\launcher.ini"); } }

        public static bool Lan
        {
            get
            {
                try
                {
                    foreach (string line in File.ReadAllLines(File_)) if (line.Trim() == "lan=1") return true;
                }
                catch (IOException) { }
                catch (UnauthorizedAccessException) { }
                return false;       // a new installation serves this PC only
            }
            set
            {
                try
                {
                    Directory.CreateDirectory(Path.GetDirectoryName(File_));
                    File.WriteAllText(File_, value ? "lan=1\r\n" : "lan=0\r\n", Encoding.ASCII);
                }
                catch (Exception e) { Log.Write("could not save the setting: " + e.Message); }
            }
        }
    }

    // What the black window used to show. Two files of at most 1 MB each.
    static class Log
    {
        const long Limit = 1024 * 1024;
        static readonly object gate = new object();
        public static string Folder { get { return Path.Combine(Program.Root, @"runtime\logs"); } }
        public static string Current { get { return Path.Combine(Folder, "server.log"); } }

        public static void Write(string line)
        {
            if (line == null) return;
            if (line.Length > 4000) line = line.Substring(0, 4000);
            lock (gate)
            {
                try
                {
                    Directory.CreateDirectory(Folder);
                    var now = new FileInfo(Current);
                    if (now.Exists && now.Length > Limit)
                    {
                        File.Delete(Current + ".1");
                        File.Move(Current, Current + ".1");
                    }
                    File.AppendAllText(Current, DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss ") + line + "\r\n", new UTF8Encoding(false));
                }
                catch (IOException) { }                  // a line lost is better than a server stopped
                catch (UnauthorizedAccessException) { }
            }
        }
    }

    // Ends the processes in it when this program ends, but not what those processes start themselves.
    static class Job
    {
        [StructLayout(LayoutKind.Sequential)]
        struct Basic
        {
            public long PerProcessUserTimeLimit, PerJobUserTimeLimit;
            public uint LimitFlags;
            public UIntPtr MinimumWorkingSetSize, MaximumWorkingSetSize;
            public uint ActiveProcessLimit;
            public UIntPtr Affinity;
            public uint PriorityClass, SchedulingClass;
        }

        [StructLayout(LayoutKind.Sequential)]
        struct Extended
        {
            public Basic BasicLimitInformation;
            public ulong ReadOperationCount, WriteOperationCount, OtherOperationCount, ReadTransferCount, WriteTransferCount, OtherTransferCount;
            public UIntPtr ProcessMemoryLimit, JobMemoryLimit, PeakProcessMemoryUsed, PeakJobMemoryUsed;
        }

        [DllImport("kernel32.dll", SetLastError = true)] static extern IntPtr CreateJobObject(IntPtr attributes, string name);
        [DllImport("kernel32.dll", SetLastError = true)] static extern bool SetInformationJobObject(IntPtr job, int kind, ref Extended info, int size);
        [DllImport("kernel32.dll", SetLastError = true)] static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);

        static IntPtr handle;      // never closed: Windows closes it when this process ends, which is the point

        public static void Add(Process process)
        {
            if (handle == IntPtr.Zero)
            {
                handle = CreateJobObject(IntPtr.Zero, null);
                var info = new Extended();
                info.BasicLimitInformation.LimitFlags = 0x2000 /* KILL_ON_JOB_CLOSE */ | 0x1000 /* SILENT_BREAKAWAY_OK */;
                if (!SetInformationJobObject(handle, 9, ref info, Marshal.SizeOf(typeof(Extended))))
                    throw new System.ComponentModel.Win32Exception();
            }
            if (!AssignProcessToJobObject(handle, process.Handle)) throw new System.ComponentModel.Win32Exception();
        }
    }

    enum Answer { Free, CampusView, Other }

    class Host : ApplicationContext
    {
        readonly EventWaitHandle show, stop;
        readonly NotifyIcon icon = new NotifyIcon();
        readonly ToolStripMenuItem openItem, lanItem;
        readonly System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer();
        Process server;
        bool lan;
        bool busy = true;               // starting, restarting or asking: one thing at a time
        bool started;
        bool asking;                    // a box is open: it pumps the menu and the timer, which must not start another

        public Host(EventWaitHandle show, EventWaitHandle stop, bool? handedOver)
        {
            this.show = show; this.stop = stop;
            lan = handedOver ?? Settings.Lan;
            var menu = new ContextMenuStrip();
            openItem = new ToolStripMenuItem("열기", null, delegate { OpenWindow(); });
            openItem.Font = new Font(openItem.Font, FontStyle.Bold);
            lanItem = new ToolStripMenuItem("다른 PC에서 접속 허용", null, delegate { ChangeLan(!lan); });
            menu.Items.Add(openItem);
            menu.Items.Add(lanItem);
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add(new ToolStripMenuItem("끄기", null, delegate { TurnOff(); }));
            icon.ContextMenuStrip = menu;
            icon.DoubleClick += delegate { OpenWindow(); };
            try { icon.Icon = Icon.ExtractAssociatedIcon(Assembly.GetExecutingAssembly().Location); }
            catch (Exception) { icon.Icon = SystemIcons.Application; }
            timer.Interval = 200;
            timer.Tick += delegate { Tick(); };
            timer.Start();
        }

        static string Url { get { return "http://localhost:" + Program.Port + "/"; } }

        async void Tick()
        {
            if (stop.WaitOne(0)) { Exit(); return; }
            if (!started) { started = true; await Begin(); return; }
            if (busy || asking) return;  // the show event stays set until there is time for it
            if (server != null && server.HasExited) { await Died(); return; }
            if (show.WaitOne(0)) OpenWindow();
        }

        async Task Begin()
        {
            Answer there = await Task.Run(() => Probe());
            if (there == Answer.CampusView)
            {
                Log.Write("a CampusView server already answers on port " + Program.Port + ": only the window is opened");
                if (!Program.Updated) OpenWindow();
                Exit();
                return;
            }
            if (there == Answer.Other) { Say(PortTaken()); Exit(); return; }
            if (!Program.Updated && UpdatePhase() == "install" &&
                !Ask("CampusView를 업데이트하는 중일 수 있습니다. 끝나면 저절로 다시 켜집니다.\n\n그래도 지금 켤까요?"))
            {
                Exit();
                return;
            }
            icon.Visible = true;
            if (!await StartServer()) { Exit(); return; }
            Settings.Lan = lan;         // only now: a start that was given up changes nothing
            busy = false;
            if (!Program.Updated)
                OpenWindow();
            else if (UpdateState("phase") == "failed")    // the helper put the previous version back
                icon.ShowBalloonTip(8000, "CampusView", "업데이트하지 못해 이전 버전으로 다시 켰습니다. 시계 옆 이 아이콘에서 화면을 열고 끕니다.", ToolTipIcon.Warning);
            else
                icon.ShowBalloonTip(8000, "CampusView 업데이트", "이제 시계 옆 이 아이콘에서 화면을 열고 끕니다.", ToolTipIcon.Info);
        }

        // True when the server answers. Otherwise the person has been told why.
        async Task<bool> StartServer()
        {
            Tip("켜는 중");
            openItem.Enabled = false;
            lanItem.Checked = lan;
            string python = Path.Combine(Program.Root, @"python\python.exe"), script = Path.Combine(Program.Root, @"server\server.py");
            if (!File.Exists(python) || !File.Exists(script))
            {
                Say("프로그램 파일이 없습니다. CampusView를 다시 설치해 주세요.\n\n" + (File.Exists(python) ? script : python));
                return false;
            }
            // Exit code 2: the port is still being let go (a server that just ended). Try again a few times.
            for (int attempt = 1; attempt <= 6; attempt++)
            {
                try { server = Spawn(python, script); }
                catch (Exception e) { Log.Write("could not start: " + e.Message); break; }
                var watch = Stopwatch.StartNew();
                while (!server.HasExited && watch.Elapsed.TotalSeconds < 120)
                {
                    if (await Task.Run(() => Probe()) == Answer.CampusView && !server.HasExited)
                    {
                        Tip(lan ? "다른 PC 접속 허용" : "이 PC에서만");
                        openItem.Enabled = true;
                        return true;
                    }
                    await Task.Delay(300);
                }
                if (!server.HasExited) break;
                int code = server.ExitCode;
                Log.Write("the server ended while starting, exit code " + code);
                if (code != 2) break;
                if (await Task.Run(() => Probe()) == Answer.Other) { StopServer(); Say(PortTaken()); return false; }
                await Task.Delay(3000);
            }
            StopServer();
            Say("CampusView 서버를 켜지 못했습니다.\n\n까닭은 아래 기록 파일에 있습니다. 담당자에게 보내 주세요.\n" + Log.Current);
            return false;
        }

        Process Spawn(string python, string script)
        {
            var info = new ProcessStartInfo(python,
                "-X utf8 -B -u \"" + script + "\" --host " + (lan ? "0.0.0.0" : "127.0.0.1") + " --port " + Program.Port);
            info.WorkingDirectory = Program.Root;
            info.UseShellExecute = false;
            info.CreateNoWindow = true;
            info.RedirectStandardOutput = info.RedirectStandardError = true;
            info.StandardOutputEncoding = info.StandardErrorEncoding = Encoding.UTF8;
            info.EnvironmentVariables["CAMPUSVIEW_LAUNCHER"] = "1";
            var process = new Process { StartInfo = info };
            process.OutputDataReceived += delegate(object s, DataReceivedEventArgs e) { Log.Write(e.Data); };
            process.ErrorDataReceived += delegate(object s, DataReceivedEventArgs e) { Log.Write(e.Data); };
            process.Start();
            try
            {
                Job.Add(process);
                process.BeginOutputReadLine();
                process.BeginErrorReadLine();
            }
            catch (Exception)
            {
                process.Kill();         // never a server without the icon that turns it off
                throw;
            }
            return process;
        }

        void StopServer()
        {
            var old = server;
            server = null;
            if (old == null) return;
            try { if (!old.HasExited) { old.Kill(); old.WaitForExit(10000); } }
            catch (Exception e) { Log.Write("stopping the server: " + e.Message); }
            old.Dispose();
        }

        async Task Died()
        {
            busy = true;
            int code = server.ExitCode;
            StopServer();
            Log.Write("the server ended, exit code " + code);
            if (code == 75) { Exit(); return; }         // closed itself to update: the installer replaces this program too
            Tip("꺼짐");
            openItem.Enabled = false;
            if (!Ask("CampusView 서버가 꺼졌습니다.\n\n다시 켤까요?\n기록 파일: " + Log.Current) || !await StartServer()) { Exit(); return; }
            busy = false;
        }

        async void ChangeLan(bool on)
        {
            if (busy || asking || on == lan) return;
            if (UpdatePhase() != "")        // restarting the server would end the update
            {
                asking = true;
                Say("업데이트를 진행하는 중에는 접속 설정을 바꿀 수 없습니다. 업데이트가 끝난 뒤 다시 해 주세요.");
                asking = false;
                return;
            }
            busy = true;
            lan = on;
            if (!on) Settings.Lan = false;      // closing is saved at once, opening once the server has started with it
            Log.Write(on ? "other PCs may connect" : "this PC only");
            StopServer();
            if (!await StartServer()) { Exit(); return; }
            Settings.Lan = on;
            busy = false;
            if (on) icon.ShowBalloonTip(8000, "다른 PC에서 접속 허용",
                "같은 학교망의 PC에서 http://" + Environment.MachineName + ":" + Program.Port + "/ 로 접속합니다.", ToolTipIcon.Info);
        }

        void TurnOff()
        {
            if (asking) return;
            asking = true;
            bool yes = UpdatePhase() == "" || Ask("업데이트를 진행하는 중입니다. 지금 끄면 업데이트가 중단될 수 있습니다.\n\n그래도 끌까요?");
            asking = false;
            if (yes) Exit();
        }

        // "backup", "download", "verify", "prepare" or "install" while an update is under way, otherwise "".
        static string UpdatePhase()
        {
            string phase = UpdateState("phase");
            double at;
            double.TryParse(UpdateState("at"), out at);
            double age = (DateTime.UtcNow - new DateTime(1970, 1, 1)).TotalSeconds - at;
            // longer than the server's longest step, the 30 minutes it gives a download
            return age < 35 * 60 && Array.IndexOf(new[] { "backup", "download", "verify", "prepare", "install" }, phase) >= 0 ? phase : "";
        }

        static string UpdateState(string key)
        {
            try
            {
                var state = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(
                    File.ReadAllText(Path.Combine(Program.Root, @"runtime\update\state.json")));
                return Convert.ToString(state[key]);
            }
            catch (Exception) { return ""; }
        }

        static Answer Probe()
        {
            using (var socket = new TcpClient())
            {
                try
                {
                    var wait = socket.BeginConnect(IPAddress.Loopback, Program.Port, null, null);
                    if (!wait.AsyncWaitHandle.WaitOne(1000)) return Answer.Free;
                    socket.EndConnect(wait);
                }
                catch (SocketException) { return Answer.Free; }
            }
            try
            {
                var request = (HttpWebRequest)WebRequest.Create("http://127.0.0.1:" + Program.Port + "/api/version");
                request.Proxy = null;
                request.Timeout = request.ReadWriteTimeout = 3000;
                request.KeepAlive = false;
                using (var response = request.GetResponse())
                using (var reader = new StreamReader(response.GetResponseStream()))
                {
                    var buffer = new char[4096];
                    int length = reader.ReadBlock(buffer, 0, buffer.Length);
                    var body = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(new string(buffer, 0, length));
                    object name;
                    return body != null && body.TryGetValue("name", out name) && (name as string) == "CampusView" ? Answer.CampusView : Answer.Other;
                }
            }
            catch (Exception) { return Answer.Other; }
        }

        static void OpenWindow()
        {
            string edge = Program.Browser ?? FindEdge();
            try
            {
                if (edge != null) { Process.Start(edge, "--app=" + Url); return; }
            }
            catch (Exception e) { Log.Write("could not open " + edge + ": " + e.Message); }
            try { Process.Start(Url); }
            catch (Exception) { Say("브라우저를 열지 못했습니다. Edge나 Chrome의 주소 창에 아래 주소를 넣어 주세요.\n\n" + Url); }
        }

        static string FindEdge()
        {
            foreach (var hive in new[] { Registry.CurrentUser, Registry.LocalMachine })
                using (var key = hive.OpenSubKey(@"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe"))
                {
                    var path = key == null ? null : key.GetValue("") as string;
                    if (path != null && File.Exists(path.Trim('"'))) return path.Trim('"');
                }
            foreach (string root in new[] { "ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA" })
            {
                string folder = Environment.GetEnvironmentVariable(root);
                if (folder == null) continue;
                string path = Path.Combine(folder, @"Microsoft\Edge\Application\msedge.exe");
                if (File.Exists(path)) return path;
            }
            return null;
        }

        static string PortTaken()
        {
            return "다른 프로그램이 " + Program.Port + "번 포트를 쓰고 있어 CampusView를 켤 수 없습니다.\n\n컴퓨터를 다시 켠 뒤 해 보고, 그래도 같으면 담당자에게 알려 주세요.";
        }

        void Tip(string state) { icon.Text = "CampusView 현황판 서버 - " + state; }     // not the teachers' "CampusView 알림"

        static void Say(string message)
        {
            Log.Write("message: " + message.Replace("\n", " "));
            if (!Program.Quiet)
                MessageBox.Show(message, "CampusView 현황판", MessageBoxButtons.OK, MessageBoxIcon.Warning, MessageBoxDefaultButton.Button1, (MessageBoxOptions)0x40000);
        }

        static bool Ask(string question)
        {
            Log.Write("question: " + question.Replace("\n", " "));
            return !Program.Quiet && MessageBox.Show(question, "CampusView 현황판", MessageBoxButtons.YesNo, MessageBoxIcon.Warning,
                MessageBoxDefaultButton.Button2, (MessageBoxOptions)0x40000) == DialogResult.Yes;
        }

        void Exit()
        {
            timer.Stop();
            icon.Visible = false;
            icon.Dispose();
            StopServer();
            Environment.Exit(0);
        }
    }
}
