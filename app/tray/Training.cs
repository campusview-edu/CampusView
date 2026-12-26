// 연수 이수증 취합 in the tray program: a teacher hands in PDF certificates, a collector sees who has and takes the files.
//
// The server (/api/agent/training/*) decides who may do what. This program adds nothing up and judges nothing.
// File names come from the server, so every one is checked before anything is written (SafePath).
using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace CampusTray
{
    // ------------------------------------------------------------------ where a downloaded file may go
    public static class SafePath
    {
        static readonly Regex Reserved = new Regex(@"^(CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(COM|LPT)[0-9¹²³])$", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);

        /// The full path for "teacher/course.pdf" under root, or null when the text is anything else:
        /// absolute, with a drive letter or stream, with "..", with a back slash or a name Windows would change.
        public static string Resolve(string root, string relative)
        {
            if (string.IsNullOrEmpty(root) || string.IsNullOrEmpty(relative) || !Path.IsPathRooted(root)) return null;
            string[] parts = relative.Split('/');
            if (parts.Length != 2 || !parts.All(Name) || !parts[1].EndsWith(".pdf", StringComparison.OrdinalIgnoreCase)) return null;
            string home = Path.GetFullPath(root).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
            string full = Path.GetFullPath(Path.Combine(home, parts[0], parts[1]));
            return full.StartsWith(home, StringComparison.OrdinalIgnoreCase) ? full : null;
        }

        static bool Name(string s)
        {
            // Windows drops trailing dots and spaces, so ".. " would become "..".
            return s.Length > 0 && s != "." && s != ".." && !s.EndsWith(".") && !s.EndsWith(" ") && !s.StartsWith(" ")
                && s.IndexOfAny(Path.GetInvalidFileNameChars()) < 0 && !Reserved.IsMatch(s.Split('.')[0].TrimEnd(' '));
        }
    }

    // ------------------------------------------------------------------ what the server told us
    public class Course
    {
        public string Id, Name;
        public override string ToString() { return Name; }
    }

    public class Certificate
    {
        public string Id, Path, UploadedAt, StaffName;
        public long Size;
        public List<string> Courses = new List<string>();
    }

    public class Collection
    {
        public string Id, Title, Note, Target, Start, End, CreatedBy;
        public int Hours;
        public bool Organizer, Closed;
        public List<Course> Courses = new List<Course>();
        public List<Certificate> MyFiles = new List<Certificate>();
        public override string ToString() { return Title + (CreatedBy == "" ? "" : "  (" + CreatedBy + " 선생님)") + (Closed ? "  [마감]" : ""); }

        public string Describe()
        {
            var lines = new List<string> { "인정 기간(이때 이수한 연수): " + Start + " ~ " + End };
            if (Closed) lines.Insert(0, "[마감] 마감된 취합이라 올리기·파일 지우기·연수 추가·알림 보내기를 할 수 없습니다.");
            if (Target != "") lines.Add("대상: " + Target);
            if (Hours > 0) lines.Add("필수 시간: " + Hours + "시간 (안내용입니다. 이수 시간 합산과 인정 판정은 하지 않습니다.)");
            lines.Add(Note == "" ? "안내 문구가 없습니다." : "\n" + Note);
            return string.Join("\n", lines).Replace("\r", "").Replace("\n", "\r\n");
        }
    }

    public class Overview
    {
        public bool Blocked;
        public long MaxBytes;
        public List<Collection> Collections = new List<Collection>();
    }

    public class Member
    {
        public string Name, Dept, Position, UploadedAt;
        public bool Submitted;
        public List<string> Courses = new List<string>();
    }

    public class DownloadResult
    {
        public int Added, Updated;
        public List<string> Failed = new List<string>();
        public string Summary { get { return "새로 받음 " + Added + ", 갱신 " + Updated + (Failed.Count > 0 ? ", 받지 못함 " + Failed.Count : ""); } }
    }

    // ------------------------------------------------------------------ the calls (all of them block: run them off the UI thread)
    public static class TrainingClient
    {
        const string Root = "/api/agent/training/";
        const int UploadTimeout = 120000;

        static string Str(IDictionary<string, object> d, string k) { object v; return d.TryGetValue(k, out v) && v != null ? Convert.ToString(v) : ""; }
        static bool Yes(IDictionary<string, object> d, string k) { object v; return d.TryGetValue(k, out v) && v is bool && (bool)v; }
        static long Num(IDictionary<string, object> d, string k) { object v; return d.TryGetValue(k, out v) && (v is int || v is long) ? Convert.ToInt64(v) : 0; }
        static IEnumerable<object> List(IDictionary<string, object> d, string k)
        {
            object v;
            return d.TryGetValue(k, out v) && v is IEnumerable && !(v is string) ? ((IEnumerable)v).Cast<object>() : Enumerable.Empty<object>();
        }
        static IEnumerable<IDictionary<string, object>> Rows(IDictionary<string, object> d, string k) { return List(d, k).OfType<IDictionary<string, object>>(); }

        static Course ToCourse(IDictionary<string, object> d) { return new Course { Id = Str(d, "id"), Name = Str(d, "name") }; }

        static Certificate ToFile(IDictionary<string, object> d)
        {
            return new Certificate
            {
                Id = Str(d, "fileId"), Path = Str(d, "path"), Size = Num(d, "size"), UploadedAt = Str(d, "uploadedAt"), StaffName = Str(d, "name"),
                Courses = Rows(d, "courses").Select(c => Str(c, "name")).ToList()
            };
        }

        static Dictionary<string, object> Get(string server, string token, string path) { return Api.Call(server, token, Root + path, null); }
        static Dictionary<string, object> Post(string server, string token, string action, Dictionary<string, object> body) { return Api.Call(server, token, Root + action, body); }
        static string Id(string id) { return "?id=" + Uri.EscapeDataString(id); }

        public static Overview Load(string server, string token)
        {
            var d = Get(server, token, "me");
            return new Overview
            {
                Blocked = Yes(d, "blocked"), MaxBytes = Num(d, "maxBytes"),
                Collections = Rows(d, "collections").Select(c => new Collection
                {
                    Id = Str(c, "id"), Title = Str(c, "title"), Note = Str(c, "note"), Target = Str(c, "target"), Start = Str(c, "start"), End = Str(c, "end"),
                    CreatedBy = Str(c, "createdBy"), Hours = (int)Num(c, "hours"), Organizer = Yes(c, "organizer"), Closed = Yes(c, "closed"),
                    Courses = Rows(c, "courses").Select(ToCourse).ToList(), MyFiles = Rows(c, "myFiles").Select(ToFile).ToList()
                }).ToList()
            };
        }

        public static Course AddCourse(string server, string token, string collection, string name, out bool existed)
        {
            var d = Post(server, token, "course", new Dictionary<string, object> { { "id", collection }, { "name", name } });
            existed = Yes(d, "existed");
            return new Course { Id = Str(d, "courseId"), Name = Str(d, "name") };
        }

        /// The size is looked at first, so that a file that is too large is never read or sent. Returns the path on the server.
        public static string Upload(string server, string token, string collection, string[] courses, string file, long maxBytes)
        {
            long size = new FileInfo(file).Length;
            if (size > maxBytes) throw new ApiError(413, "파일은 " + maxBytes / 1024 / 1024 + "MB까지 올릴 수 있습니다. 고른 파일은 " + (size / 1048576.0).ToString("0.0") + "MB입니다.");
            var body = new Dictionary<string, object> { { "id", collection }, { "courses", courses }, { "file", Convert.ToBase64String(File.ReadAllBytes(file)) } };
            return Str(Api.Call(server, token, Root + "upload", body, UploadTimeout, int.MaxValue), "path");
        }

        public static void Delete(string server, string token, string fileId) { Post(server, token, "delete", new Dictionary<string, object> { { "fileId", fileId } }); }
        public static void Organize(string server, string token, string collection) { Post(server, token, "organize", new Dictionary<string, object> { { "id", collection } }); }

        public static void SetClosed(string server, string token, string collection, bool closed) { Post(server, token, "close", new Dictionary<string, object> { { "id", collection }, { "closed", closed } }); }

        public static List<Member> Status(string server, string token, string collection)
        {
            return Rows(Get(server, token, "status" + Id(collection)), "people").Select(p => new Member
            {
                Name = Str(p, "name"), Dept = Str(p, "dept"), Position = Str(p, "position"), Submitted = Yes(p, "submitted"), UploadedAt = Str(p, "uploadedAt"),
                Courses = List(p, "courses").OfType<string>().ToList()
            }).ToList();
        }

        public static List<Certificate> Files(string server, string token, string collection)
        {
            return Rows(Get(server, token, "files" + Id(collection)), "files").Select(ToFile).ToList();
        }

        /// Writes one file under folder. True when a file of that name was there and has been replaced.
        public static bool Save(string server, string token, string folder, string fileId, string relative)
        {
            string target = SafePath.Resolve(folder, relative);
            if (target == null) throw new IOException("서버가 보낸 파일 이름이 안전하지 않아 저장하지 않았습니다.");
            byte[] bytes = Api.Download(server, token, Root + "file" + Id(fileId));
            string home = Path.GetDirectoryName(target);
            Directory.CreateDirectory(home);
            string temp = Path.Combine(home, "." + Guid.NewGuid().ToString("N") + ".tmp");
            try
            {
                File.WriteAllBytes(temp, bytes);
                bool existed = File.Exists(target);
                if (existed) File.Replace(temp, target, null); else File.Move(temp, target);
                return existed;
            }
            finally { if (File.Exists(temp)) File.Delete(temp); }
        }

        public static DownloadResult DownloadAll(string server, string token, string collection, string folder, Action<int, int> progress)
        {
            var files = Files(server, token, collection);
            var result = new DownloadResult();
            for (int i = 0; i < files.Count; i++)
            {
                if (progress != null) progress(i + 1, files.Count);
                var f = files[i];
                try { if (Save(server, token, folder, f.Id, f.Path)) result.Updated++; else result.Added++; }
                catch (ApiError e)
                {
                    if (e.Status == 401 || e.Status == 403) throw;
                    result.Failed.Add(f.Path + ": " + e.Message);
                    if (e.Status == 0)                       // the server is gone: do not wait for every remaining file
                    {
                        for (int k = i + 1; k < files.Count; k++) result.Failed.Add(files[k].Path + ": 연결이 끊겨 받지 않았습니다.");
                        break;
                    }
                }
                catch (IOException e) { result.Failed.Add(f.Path + ": " + e.Message); }
                catch (UnauthorizedAccessException e) { result.Failed.Add(f.Path + ": " + e.Message); }
            }
            return result;
        }

        public static void SaveExcel(string server, string token, string collection, string file)
        {
            File.WriteAllBytes(file, Api.Download(server, token, Root + "export.xlsx" + Id(collection)));
        }

        public static int Notify(string server, string token, string collection, string date)
        {
            return (int)Num(Post(server, token, "notify", new Dictionary<string, object> { { "id", collection }, { "date", date } }), "sent");
        }
    }

    // ------------------------------------------------------------------ what both windows share
    public abstract class TrainingForm : Form
    {
        protected readonly Tray tray;
        protected readonly ComboBox pick = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList, Anchor = AnchorStyles.Left | AnchorStyles.Right, Margin = new Padding(0, 0, 8, 0) };
        protected readonly TextBox about = new TextBox { Multiline = true, ReadOnly = true, ScrollBars = ScrollBars.Vertical, BorderStyle = BorderStyle.FixedSingle, BackColor = Ui.Soft, Dock = DockStyle.Fill, Margin = new Padding(0, 0, 0, 12) };
        protected readonly TableLayoutPanel body = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 1, Margin = new Padding(0) };
        readonly Label status = Ui.Text(" ", 9.5F, false, Ui.Muted);
        protected Overview data = new Overview();
        readonly string server, token;                 // the account this window was opened for
        bool working, filling;

        protected TrainingForm(Tray owner, string title)
        {
            tray = owner;
            server = Config.Server; token = Config.Token;
            Ui.Setup(this, title);
        }

        protected string Server { get { return server; } }
        protected string Token { get { return token; } }
        protected Collection Current { get { return pick.SelectedItem as Collection; } }

        /// The collection picker and its notice on top, the window's own rows below, one status line at the bottom.
        protected void Frame()
        {
            var outer = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 1, Padding = new Padding(16), Margin = new Padding(0) };
            outer.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100F));
            outer.RowStyles.Add(new RowStyle(SizeType.Percent, 100F));
            outer.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            body.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100F));
            var head = Line(pick, Ui.Button("새로 고침", false, delegate { Reload(); }));
            head.Margin = new Padding(0, 0, 0, 8);
            Add(head);
            Add(about, SizeType.Absolute, 96F);
            status.Margin = new Padding(0, 8, 0, 0);
            status.MaximumSize = new Size(700, 0);
            outer.Controls.Add(body, 0, 0);
            outer.Controls.Add(status, 0, 1);
            Controls.Add(outer);
            pick.SelectedIndexChanged += delegate { if (!filling) { Say("", false); Picked(); } };
        }

        protected void Add(Control c, SizeType type, float height)
        {
            body.RowStyles.Add(new RowStyle(type, height));
            body.Controls.Add(c, 0, body.RowStyles.Count - 1);
        }
        protected void Add(Control c) { Add(c, SizeType.AutoSize, 0F); }

        /// One control that takes the width, and buttons after it.
        protected static TableLayoutPanel Line(Control wide, params Control[] after)
        {
            var t = new TableLayoutPanel { AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink, ColumnCount = after.Length + 1, RowCount = 1, Margin = new Padding(0), Anchor = AnchorStyles.Left | AnchorStyles.Right };
            t.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100F));
            wide.Anchor = AnchorStyles.Left | AnchorStyles.Right;
            t.Controls.Add(wide, 0, 0);
            for (int i = 0; i < after.Length; i++)
            {
                t.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
                t.Controls.Add(after[i], i + 1, 0);
            }
            return t;
        }

        protected static ListView Table(params object[] columns)
        {
            var v = new ListView { View = System.Windows.Forms.View.Details, FullRowSelect = true, HideSelection = false, MultiSelect = false, Dock = DockStyle.Fill, BorderStyle = BorderStyle.FixedSingle, ShowItemToolTips = true, Margin = new Padding(0, 4, 0, 8) };
            for (int i = 0; i < columns.Length; i += 2) v.Columns.Add((string)columns[i], (int)columns[i + 1]);
            return v;
        }

        protected void Say(string s, bool bad) { status.Text = s == "" ? " " : s; status.ForeColor = bad ? Ui.Danger : Ui.Muted; }

        protected string Said { get { return status.Text.Trim(); } }

        /// Progress from the background thread.
        protected void SayLater(string s)
        {
            if (IsDisposed || !IsHandleCreated) return;
            try { BeginInvoke((Action)(() => Say(s, false))); } catch (InvalidOperationException) { }
        }

        /// One thing at a time, off the UI thread's way. False when it failed; the reason is then on the status line.
        protected async Task<bool> Run(string doing, Func<Task> work)
        {
            if (working) return false;
            working = true;
            body.Enabled = false;
            UseWaitCursor = true;
            Say(doing, false);
            string failed = null;
            int code = 0;
            try { await work(); }
            catch (ApiError e) { failed = e.Message; code = e.Status; }
            catch (IOException e) { failed = e.Message; }
            catch (UnauthorizedAccessException e) { failed = e.Message; }
            finally { working = false; }
            if (IsDisposed) return failed == null;
            body.Enabled = true;
            UseWaitCursor = false;
            if (failed == null) return true;
            Say(failed, true);
            if (code == 401) tray.Check();
            else Ui.Error(this, failed);
            return false;
        }

        protected async void Reload() { await Refill(null, ""); }

        /// Asks the server again and keeps the chosen collection.
        protected async Task<bool> Refill(string keep, string then)
        {
            if (keep == null && Current != null) keep = Current.Id;
            Overview got = null;
            if (!await Run("불러오는 중…", async () => got = await Task.Run(() => TrainingClient.Load(Server, Token))) || IsDisposed) return false;
            data = got;
            filling = true;
            pick.Items.Clear();
            foreach (var c in data.Collections) pick.Items.Add(c);
            int at = data.Collections.FindIndex(c => c.Id == keep);
            if (pick.Items.Count > 0) pick.SelectedIndex = Math.Max(0, at);
            filling = false;
            Say(then, false);
            Picked();
            return true;
        }

        protected abstract void Picked();

        protected override void OnShown(EventArgs e) { base.OnShown(e); Reload(); }

        protected override void OnFormClosing(FormClosingEventArgs e)
        {
            if (working && e.CloseReason == CloseReason.UserClosing && Config.Token == token)
            {
                e.Cancel = true;
                Say("처리하는 중입니다. 끝난 뒤에 닫아 주세요.", false);
            }
            base.OnFormClosing(e);
        }
    }

    // ------------------------------------------------------------------ 연수 이수증 제출 (every teacher)
    public class SubmitForm : TrainingForm
    {
        readonly CheckedListBox courses = new CheckedListBox { CheckOnClick = true, IntegralHeight = false, Dock = DockStyle.Fill, Margin = new Padding(0, 4, 0, 8) };
        readonly TextBox name = new TextBox { MaxLength = 80, Margin = new Padding(0, 3, 8, 0) };
        readonly TextBox file = new TextBox { ReadOnly = true, Margin = new Padding(0, 3, 8, 0) };
        readonly ListView mine = Table("저장된 이름", 240, "연수", 240, "크기", 70, "올린 날", 100);
        readonly Button add, choose, send, remove;
        string shownId = "";

        public SubmitForm(Tray owner) : base(owner, "연수 이수증 제출")
        {
            ClientSize = new Size(720, 680);
            MinimumSize = new Size(640, 600);
            SuspendLayout();
            Frame();
            Add(Ui.Text("이수한 연수 (하나의 이수증에 여러 연수가 있으면 모두 체크)", 9.5F, true, Ui.Ink));
            Add(courses, SizeType.Percent, 50F);
            add = Ui.Button("직접 추가", false, async delegate { await AddCourse(); });
            Add(Ui.Text("목록에 없으면 연수 이름을 적어 추가하세요. 다른 선생님 목록에도 보입니다.", 9F, false, Ui.Muted));
            Add(Line(name, add));
            choose = Ui.Button("PDF 선택", false, delegate { Choose(); });
            send = Ui.Button("올리기", true, async delegate { await Send(); });
            var row = Line(file, choose, send);
            row.Margin = new Padding(0, 12, 0, 0);
            Add(row);
            Add(Ui.Text("PDF만, 20MB까지. 이 창에 파일을 끌어다 놓아도 됩니다. 체크한 연수에 전에 올린 파일이 있으면 새 파일로 바뀝니다.", 9F, false, Ui.Muted));
            var head = Ui.Text("내가 올린 파일", 9.5F, true, Ui.Ink);
            head.Margin = new Padding(0, 12, 0, 0);
            Add(head);
            Add(mine, SizeType.Percent, 50F);
            remove = Ui.Button("고른 파일 지우기", false, async delegate { await Remove(); });
            Add(Ui.Row(remove));
            mine.SelectedIndexChanged += delegate { remove.Enabled = mine.SelectedItems.Count == 1 && Current != null && !Current.Closed; };
            ResumeLayout(false);
            PerformAutoScale();
            PerformLayout();
            Picked();
            AllowDrop = true;                                    // a PDF dragged from a folder, the same as [PDF 선택]
            DragEnter += delegate(object s, DragEventArgs e) { e.Effect = choose.Enabled && Dropped(e) != null ? DragDropEffects.Copy : DragDropEffects.None; };
            DragDrop += delegate(object s, DragEventArgs e) { string f = Dropped(e); if (choose.Enabled && f != null) { file.Text = f; Say("", false); } };
        }

        /// The one PDF being dragged, or null.
        static string Dropped(DragEventArgs e)
        {
            var f = e.Data.GetData(DataFormats.FileDrop) as string[];
            return f != null && f.Length == 1 && f[0].EndsWith(".pdf", StringComparison.OrdinalIgnoreCase) ? f[0] : null;
        }

        protected override void Picked()
        {
            var c = Current;
            var ticked = new HashSet<string>(c != null && c.Id == shownId ? Ticked() : new string[0]);
            if (c == null || c.Id != shownId) file.Text = "";
            shownId = c == null ? "" : c.Id;
            about.Text = c == null ? "지금 제출을 받는 연수가 없습니다. 담당 선생님이 CampusView에서 취합을 만들면 여기에 보입니다." : c.Describe();
            courses.Items.Clear();
            mine.Items.Clear();
            choose.Enabled = send.Enabled = c != null && !c.Closed;
            add.Enabled = name.Enabled = choose.Enabled && !data.Blocked;
            remove.Enabled = false;
            if (c == null) return;
            foreach (var x in c.Courses) courses.Items.Add(x, ticked.Contains(x.Id));
            foreach (var f in c.MyFiles)
            {
                string slash = f.Path.Substring(f.Path.IndexOf('/') + 1);
                var r = new ListViewItem(slash) { Tag = f, ToolTipText = f.Path };
                r.SubItems.AddRange(new[] { string.Join(", ", f.Courses), (f.Size / 1048576.0).ToString("0.0") + "MB", f.UploadedAt.Length >= 10 ? f.UploadedAt.Substring(0, 10) : f.UploadedAt });
                mine.Items.Add(r);
            }
        }

        string[] Ticked() { return courses.CheckedItems.Cast<Course>().Select(x => x.Id).ToArray(); }

        async Task AddCourse()
        {
            var c = Current;
            string text = name.Text.Trim();
            if (c == null) return;
            if (text == "") { Say("추가할 연수 이름을 적어 주세요.", true); return; }
            Course made = null;
            bool existed = false;
            if (!await Run("추가하는 중…", async () => made = await Task.Run(() => TrainingClient.AddCourse(Server, Token, c.Id, text, out existed)))) return;
            if (!await Refill(c.Id, existed ? "이미 목록에 있는 연수라 그 항목을 체크했습니다: " + made.Name : "목록에 추가하고 체크했습니다: " + made.Name)) return;
            name.Text = "";
            for (int i = 0; i < courses.Items.Count; i++) if (((Course)courses.Items[i]).Id == made.Id) courses.SetItemChecked(i, true);
        }

        void Choose()
        {
            using (var d = new OpenFileDialog { Filter = "PDF 파일 (*.pdf)|*.pdf", Title = "이수증 PDF 선택" })
                if (d.ShowDialog(this) == DialogResult.OK) { file.Text = d.FileName; Say("", false); }
        }

        async Task Send()
        {
            var c = Current;
            if (c == null) return;
            string path = file.Text;
            var ids = Ticked();
            if (ids.Length == 0) { Say("이수한 연수를 하나 이상 체크해 주세요.", true); return; }
            if (path == "") { Say("올릴 PDF를 선택해 주세요.", true); return; }
            long max = data.MaxBytes;
            string stored = null;
            if (!await Run("올리는 중… 파일이 크면 시간이 걸립니다.", async () => stored = await Task.Run(() => TrainingClient.Upload(Server, Token, c.Id, ids, path, max)))) return;
            if (IsDisposed) return;
            file.Text = "";
            foreach (int i in courses.CheckedIndices.Cast<int>().ToArray()) courses.SetItemChecked(i, false);
            await Refill(c.Id, "올렸습니다: " + stored);
        }

        async Task Remove()
        {
            var c = Current;
            if (c == null || mine.SelectedItems.Count != 1) return;
            var f = (Certificate)mine.SelectedItems[0].Tag;
            if (!Ui.Ask(this, "올린 파일을 지울까요?\n" + f.Path + "\n지우면 되돌릴 수 없습니다.")) return;
            if (!await Run("지우는 중…", () => Task.Run(() => TrainingClient.Delete(Server, Token, f.Id)))) return;
            await Refill(c.Id, "지웠습니다.");
        }
    }

    // ------------------------------------------------------------------ 이수증 취합하기 (collector)
    public class CollectForm : TrainingForm
    {
        readonly Label summary = Ui.Text(" ", 9.5F, true, Ui.Ink);
        readonly ComboBox filter = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList, Width = 130, Margin = new Padding(0, 3, 0, 0) };
        readonly ListView people = Table("이름", 100, "부서", 110, "직위", 80, "제출", 50, "제출한 연수", 260, "최근 제출일", 100);
        readonly TextBox folder = new TextBox { ReadOnly = true, Margin = new Padding(0, 3, 8, 0) };
        readonly DateTimePicker due = new DateTimePicker { Format = DateTimePickerFormat.Custom, CustomFormat = "yyyy-MM-dd", Width = 130, Margin = new Padding(0, 3, 8, 0) };
        readonly Button join, close, download, open, excel, notify;
        List<Member> members = new List<Member>();

        static string Remembered { get { return Path.Combine(Config.Folder, "training-folder.txt"); } }

        public CollectForm(Tray owner) : base(owner, "이수증 취합하기")
        {
            ClientSize = new Size(760, 680);
            MinimumSize = new Size(700, 600);
            SuspendLayout();
            Frame();
            join = Ui.Button("이 취합의 담당자로 참여", true, async delegate { await Join(); });
            close = Ui.Button("취합 마감", false, async delegate { await ToggleClosed(); });
            Add(Ui.Row(join, close));
            filter.Items.AddRange(new object[] { "모두 보기", "미제출만", "제출만" });
            filter.SelectedIndex = 0;
            filter.SelectedIndexChanged += delegate { FillPeople(); };
            var head = Line(summary, filter);
            summary.Anchor = AnchorStyles.Left;
            Add(head);
            Add(people, SizeType.Percent, 100F);
            Add(Ui.Text("내려받을 폴더 (폴더 안에 교사이름\\연수명.pdf 로 저장)", 9.5F, true, Ui.Ink));
            Add(Line(folder, Ui.Button("폴더 바꾸기", false, delegate { ChooseFolder(); })));
            download = Ui.Button("파일 모두 내려받기", true, async delegate { await Download(); });
            open = Ui.Button("폴더 열기", false, delegate { if (Directory.Exists(folder.Text)) Process.Start("explorer.exe", "\"" + folder.Text + "\""); });
            excel = Ui.Button("엑셀 내려받기", false, async delegate { await Excel(); });
            var row = Ui.Row(download, open, excel);
            row.Margin = new Padding(0, 8, 0, 0);
            Add(row);
            Add(Ui.Text("같은 이름은 덮어씁니다. 서버에서 지워졌거나 이름이 바뀐 예전 파일은 폴더에 남습니다.", 9F, false, Ui.Muted));
            due.MinDate = DateTime.Today;
            due.MaxDate = DateTime.Today.AddDays(59);
            due.Value = DateTime.Today.AddDays(7);
            notify = Ui.Button("미제출자에게 알림 보내기", false, async delegate { await Notify(); });
            var label = Ui.Text("제출 기한", 9.5F, true, Ui.Ink);
            label.Margin = new Padding(0, 8, 8, 0);
            var send = Ui.Row(label, due, notify);
            send.Margin = new Padding(0, 12, 0, 0);
            Add(send);
            try { if (File.Exists(Remembered)) folder.Text = File.ReadAllText(Remembered, Encoding.UTF8).Trim(); }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
            ResumeLayout(false);
            PerformAutoScale();
            PerformLayout();
            Picked();
        }

        protected override async void Picked()
        {
            var c = Current;
            about.Text = c == null ? "아직 취합이 없습니다. CampusView 웹의 「연수 이수증」 화면에서 먼저 만들어 주세요." : c.Describe();
            members = new List<Member>();
            FillPeople();
            join.Visible = c != null && !c.Organizer && !data.Blocked;
            close.Visible = c != null && c.Organizer && !data.Blocked;
            close.Text = c != null && c.Closed ? "마감 해제" : "취합 마감";
            Allow(false);
            if (c == null) return;
            if (data.Blocked) { summary.Text = "관리자가 이수증 취합 권한을 차단했습니다. 관리자에게 문의하세요."; return; }
            if (!c.Organizer) { summary.Text = "담당자로 참여하면 제출 현황과 파일을 볼 수 있습니다."; return; }
            summary.Text = "현황을 불러오는 중…";
            string before = Said;                        // what the last action reported stays
            List<Member> got = null;
            if (!await Run("현황을 불러오는 중…", async () => got = await Task.Run(() => TrainingClient.Status(Server, Token, c.Id))) || IsDisposed)
            {
                if (!IsDisposed) summary.Text = "현황을 불러오지 못했습니다.";
                return;
            }
            if (Current != c) return;
            members = got;
            Say(before, false);
            FillPeople();
            Allow(true);
        }

        void Allow(bool on)
        {
            download.Enabled = excel.Enabled = on;
            open.Enabled = true;
            close.Enabled = on;
            notify.Enabled = due.Enabled = on && !Current.Closed && members.Any(m => !m.Submitted);
        }

        void FillPeople()
        {
            people.BeginUpdate();
            people.Items.Clear();
            foreach (var m in members.Where(m => filter.SelectedIndex == 0 || (filter.SelectedIndex == 1) != m.Submitted))
            {
                var r = new ListViewItem(m.Name) { ToolTipText = string.Join(", ", m.Courses) };
                r.SubItems.AddRange(new[] { m.Dept, m.Position, m.Submitted ? "O" : "", string.Join(", ", m.Courses), m.UploadedAt.Length >= 10 ? m.UploadedAt.Substring(0, 10) : "" });
                people.Items.Add(r);
            }
            people.EndUpdate();
            int done = members.Count(m => m.Submitted);
            summary.Text = members.Count == 0 ? " " : "교직원 " + members.Count + "명 · 제출 " + done + "명 · 미제출 " + (members.Count - done) + "명";
        }

        async Task Join()
        {
            var c = Current;
            if (c == null || !Ui.Ask(this, "「" + c.Title + "」의 담당자가 될까요?\n담당자는 다른 선생님이 올린 이수증을 볼 수 있고, 참여와 내려받기는 기록됩니다.")) return;
            if (!await Run("참여하는 중…", () => Task.Run(() => TrainingClient.Organize(Server, Token, c.Id)))) return;
            await Refill(c.Id, "담당자가 되었습니다.");
        }

        async Task ToggleClosed()
        {
            var c = Current;
            if (c == null) return;
            bool closed = !c.Closed;
            if (!Ui.Ask(this, "「" + c.Title + "」" + (closed ? "을(를) 마감할까요?\n더 이상 올리거나 지우거나 알림을 보낼 수 없고, 보낸 미제출 알림은 끝납니다. 마감은 해제할 수 있지만 끝난 알림은 되살아나지 않습니다." : "의 마감을 해제할까요?"))) return;
            if (!await Run("처리하는 중…", () => Task.Run(() => TrainingClient.SetClosed(Server, Token, c.Id, closed)))) return;
            await Refill(c.Id, closed ? "마감했습니다." : "마감을 해제했습니다.");
        }

        bool ChooseFolder()
        {
            using (var d = new FolderBrowserDialog { Description = "이수증을 내려받을 폴더를 고르세요.", SelectedPath = folder.Text })
            {
                if (d.ShowDialog(this) != DialogResult.OK) return false;
                folder.Text = d.SelectedPath;
            }
            try
            {
                Directory.CreateDirectory(Config.Folder);
                File.WriteAllText(Remembered, folder.Text, new UTF8Encoding(false));
            }
            catch (IOException e) { Say("폴더를 기억하지 못했습니다. " + e.Message, true); }
            catch (UnauthorizedAccessException e) { Say("폴더를 기억하지 못했습니다. " + e.Message, true); }
            return true;
        }

        async Task Download()
        {
            var c = Current;
            if (c == null) return;
            if (!Directory.Exists(folder.Text) && !ChooseFolder()) return;
            string to = folder.Text;
            DownloadResult result = null;
            Action<int, int> progress = (i, n) => SayLater("내려받는 중… " + i + " / " + n);
            if (!await Run("파일 목록을 받는 중…", async () => result = await Task.Run(() => TrainingClient.DownloadAll(Server, Token, c.Id, to, progress))) || IsDisposed) return;
            // Progress messages still waiting in the queue must not cover the result.
            BeginInvoke((Action)(() => Say(result.Added + result.Updated + result.Failed.Count == 0 ? "아직 올라온 파일이 없습니다." : result.Summary, result.Failed.Count > 0)));
            if (result.Failed.Count > 0)
                Ui.Error(this, result.Summary + "\n\n" + string.Join("\n", result.Failed.Take(8)) + (result.Failed.Count > 8 ? "\n외 " + (result.Failed.Count - 8) + "건" : "") + "\n\n파일이 열려 있으면 닫고 다시 내려받으세요.");
        }

        async Task Excel()
        {
            var c = Current;
            if (c == null) return;
            string to;
            using (var d = new SaveFileDialog { Filter = "Excel 파일 (*.xlsx)|*.xlsx", FileName = "연수이수증현황.xlsx" })
            {
                if (d.ShowDialog(this) != DialogResult.OK) return;
                to = d.FileName;
            }
            if (!await Run("엑셀을 받는 중…", () => Task.Run(() => TrainingClient.SaveExcel(Server, Token, c.Id, to)))) return;
            Say("저장했습니다: " + to, false);
        }

        async Task Notify()
        {
            var c = Current;
            int waiting = members.Count(m => !m.Submitted);
            string date = due.Value.ToString("yyyy-MM-dd");
            if (c == null || !Ui.Ask(this, "아직 제출하지 않은 " + waiting + "명에게 기한 알림을 보낼까요?\n제출 기한: " + date)) return;
            int sent = 0;
            if (!await Run("알림을 보내는 중…", async () => sent = await Task.Run(() => TrainingClient.Notify(Server, Token, c.Id, date)))) return;
            Say(sent == 0 ? "알릴 사람이 없습니다. 모두 제출했습니다." : sent + "명에게 알림을 보냈습니다.", false);
        }
    }
}
