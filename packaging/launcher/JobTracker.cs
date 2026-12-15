// JobTracker portable Windows launcher and updater coordinator.
// Compiled with the .NET Framework 4 C# compiler bundled with Windows.

using System;
using System.Collections;
using System.Collections.Generic;
using System.ComponentModel;
using System.Drawing;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Diagnostics;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Win32.SafeHandles;

namespace JobTrackerLauncher
{
    static class Program
    {
        [STAThread]
        static int Main(string[] args)
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            LauncherContext context = new LauncherContext(args);
            return context.Run();
        }
    }

    class LauncherContext
    {
        private readonly string[] _args;
        private readonly string _root;
        private readonly string _dataDir;
        private readonly string _appDir;
        private readonly string _backendDir;
        private readonly string _frontendDir;
        private readonly string _backendExe;
        private readonly string _versionFile;
        private readonly string _exePath;
        private readonly string _logsDir;
        private readonly string _updatesDir;
        private readonly string _updateDir;
        private readonly string _runtimeFile;
        private readonly string _applyRequestFile;
        private readonly string _pendingFile;
        private readonly string _shutdownEventName;
        private readonly string _mutexName;
        private readonly string _dirHash;
        private readonly string _logPath;

        private bool _noBrowser;
        private int _preferredBackendPort = 43822;
        private int _preferredFrontendPort = 43821;

        private Mutex _instanceMutex;
        private bool _hasMutex;
        private EventWaitHandle _shutdownEvent;
        private Form _form;
        private Label _statusLabel;
        private PictureBox _logoBox;
        private NotifyIcon _tray;
        private System.Windows.Forms.Timer _timer;
        private JobChildProcess _backendProcess;
        private IntPtr _jobHandle = IntPtr.Zero;
        private bool _exiting;
        private bool _busy;
        private int _backendPort;
        private int _frontendPort;
        private string _version = "";
        private string _url = "";
        private Dictionary<string, object> _pendingUpdate;
        private readonly object _logLock = new object();
        private readonly object _childLock = new object();

        public LauncherContext(string[] args)
        {
            _args = args ?? new string[0];
            _exePath = Assembly.GetExecutingAssembly().Location;
            _root = Path.GetFullPath(AppDomain.CurrentDomain.BaseDirectory).TrimEnd('\\', '/');
            _appDir = Path.Combine(_root, "app");
            _backendDir = Path.Combine(_appDir, "backend");
            _frontendDir = Path.Combine(_appDir, "frontend");
            _backendExe = Path.Combine(_backendDir, "jat-backend.exe");
            _versionFile = Path.Combine(_appDir, "version.json");
            _dataDir = ResolveDataDir();
            _logsDir = Path.Combine(_dataDir, "logs");
            _updatesDir = Path.Combine(_dataDir, "updates");
            _updateDir = Path.Combine(_dataDir, "update");
            _runtimeFile = Path.Combine(_dataDir, "runtime.json");
            _applyRequestFile = Path.Combine(_updateDir, "apply-request.json");
            _pendingFile = Path.Combine(_updateDir, "pending.json");
            _logPath = Path.Combine(_logsDir, "launcher.log");
            _dirHash = HashText(_dataDir.ToLowerInvariant());
            _shutdownEventName = "Local\\JobTrackerShutdown_" + _dirHash;
            _mutexName = "Local\\JobTrackerInstance_" + _dirHash;
        }

        private string ResolveDataDir()
        {
            string custom = GetOption("--data-dir");
            if (!string.IsNullOrEmpty(custom))
            {
                if (!Path.IsPathRooted(custom)) custom = Path.Combine(_root, custom);
                return Path.GetFullPath(custom);
            }
            return Path.Combine(_root, "data");
        }

        private string GetOption(string name)
        {
            for (int i = 0; i < _args.Length; i++)
            {
                if (string.Equals(_args[i], name, StringComparison.OrdinalIgnoreCase) && i + 1 < _args.Length)
                    return _args[i + 1];
                string prefix = name + "=";
                if (_args[i].StartsWith(prefix, StringComparison.OrdinalIgnoreCase))
                    return _args[i].Substring(prefix.Length);
            }
            return null;
        }

        private bool HasFlag(string name)
        {
            foreach (string arg in _args)
                if (string.Equals(arg, name, StringComparison.OrdinalIgnoreCase)) return true;
            return false;
        }

        public int Run()
        {
            _noBrowser = HasFlag("--no-browser");
            int parsed;
            if (int.TryParse(GetOption("--backend-port"), out parsed) && parsed > 0 && parsed < 65536)
                _preferredBackendPort = parsed;
            if (int.TryParse(GetOption("--frontend-port"), out parsed) && parsed > 0 && parsed < 65536)
                _preferredFrontendPort = parsed;

            if (HasFlag("--stop")) return StopRunningInstance();

            try
            {
                Directory.CreateDirectory(_dataDir);
                Directory.CreateDirectory(_logsDir);
                Directory.CreateDirectory(_updatesDir);
                Directory.CreateDirectory(_updateDir);
            }
            catch (Exception error)
            {
                MessageBox.Show("JobTracker could not prepare its data folder:\n\n" + error.Message,
                    "JobTracker", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return 1;
            }

            bool createdNew;
            try
            {
                _instanceMutex = new Mutex(true, _mutexName, out createdNew);
                _hasMutex = createdNew;
            }
            catch
            {
                createdNew = false;
            }

            if (!createdNew)
            {
                OpenExistingInstance();
                return 0;
            }

            // One non-inheritable job handle per running launcher instance. It is
            // deliberately kept open for the whole process lifetime: Windows closes
            // it when this process exits or is killed, terminating the backend tree.
            try
            {
                _jobHandle = NativeJob.CreateKillOnCloseJob();
                Log("Launcher job object created (kill-on-close, non-inheritable).");
            }
            catch (Exception error)
            {
                Log("Could not create launcher job object: " + error.Message);
                MessageBox.Show("JobTracker could not initialize its process containment.\n\n" + error.Message,
                    "JobTracker", MessageBoxButtons.OK, MessageBoxIcon.Error);
                ReleaseMutex();
                return 1;
            }

            try
            {
                _shutdownEvent = new EventWaitHandle(false, EventResetMode.ManualReset, _shutdownEventName);
            }
            catch { _shutdownEvent = null; }

            BuildSplash();
            _form.Shown += delegate
            {
                Thread worker = new Thread(StartupWorker);
                worker.IsBackground = true;
                worker.Name = "JobTrackerStartup";
                worker.Start();
            };
            Application.Run(_form);
            ReleaseMutex();
            return 0;
        }

        private void OpenExistingInstance()
        {
            string url = null;
            try
            {
                Dictionary<string, object> runtime = ReadJsonObject(_runtimeFile);
                if (runtime != null) url = Convert.ToString(runtime.ContainsKey("url") ? runtime["url"] : null);
            }
            catch { }
            if (!_noBrowser && !string.IsNullOrEmpty(url))
            {
                try { Process.Start(new ProcessStartInfo(url) { UseShellExecute = true }); } catch { }
            }
        }

        private int StopRunningInstance()
        {
            try
            {
                Dictionary<string, object> runtime = ReadJsonObject(_runtimeFile);
                int pid = runtime != null ? ToInt(runtime.ContainsKey("pid") ? runtime["pid"] : null, 0) : 0;
                try
                {
                    using (EventWaitHandle handle = EventWaitHandle.OpenExisting(_shutdownEventName))
                    {
                        handle.Set();
                    }
                }
                catch { }
                if (pid > 0)
                {
                    Process process = null;
                    try { process = Process.GetProcessById(pid); } catch { }
                    if (process != null)
                    {
                        if (!process.WaitForExit(15000))
                        {
                            try { process.Kill(); } catch { }
                        }
                        try { process.Dispose(); } catch { }
                    }
                }
                return 0;
            }
            catch
            {
                return 0;
            }
        }

        private void ReleaseMutex()
        {
            if (_hasMutex && _instanceMutex != null)
            {
                try { _instanceMutex.ReleaseMutex(); } catch { }
            }
            _hasMutex = false;
            try { if (_instanceMutex != null) _instanceMutex.Dispose(); } catch { }
            _instanceMutex = null;
        }

        private void BuildSplash()
        {
            Form form = new Form();
            form.Text = "JobTracker";
            form.FormBorderStyle = FormBorderStyle.None;
            form.StartPosition = FormStartPosition.CenterScreen;
            form.ClientSize = new Size(470, 255);
            form.BackColor = Color.FromArgb(11, 39, 36);
            form.ShowInTaskbar = true;
            try { form.Icon = Icon.ExtractAssociatedIcon(_exePath); } catch { }
            form.FormClosing += delegate(object sender, FormClosingEventArgs e)
            {
                if (!_exiting)
                {
                    e.Cancel = true;
                    InitiateExit(0);
                }
            };

            Panel border = new Panel();
            border.Dock = DockStyle.Fill;
            border.BackColor = Color.FromArgb(11, 39, 36);
            border.Padding = new Padding(28, 26, 28, 22);
            form.Controls.Add(border);

            PictureBox logo = new PictureBox();
            logo.Size = new Size(62, 62);
            logo.Location = new Point(28, 26);
            logo.SizeMode = PictureBoxSizeMode.Zoom;
            logo.BackColor = Color.Transparent;
            try
            {
                using (Stream stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("JobTracker.icon.png"))
                {
                    if (stream != null) logo.Image = Image.FromStream(stream);
                }
            }
            catch { }
            border.Controls.Add(logo);

            Label title = new Label();
            title.Text = "JobTracker";
            title.ForeColor = Color.White;
            title.Font = new Font("Segoe UI", 22F, FontStyle.Bold);
            title.AutoSize = true;
            title.Location = new Point(102, 28);
            border.Controls.Add(title);

            Label subtitle = new Label();
            subtitle.Text = "Your job search workspace · portable";
            subtitle.ForeColor = Color.FromArgb(158, 206, 195);
            subtitle.Font = new Font("Segoe UI", 9.5F, FontStyle.Regular);
            subtitle.AutoSize = true;
            subtitle.Location = new Point(106, 66);
            border.Controls.Add(subtitle);

            Panel divider = new Panel();
            divider.BackColor = Color.FromArgb(28, 76, 68);
            divider.Location = new Point(28, 112);
            divider.Size = new Size(414, 1);
            border.Controls.Add(divider);

            Label status = new Label();
            status.Text = "Preparing…";
            status.ForeColor = Color.FromArgb(225, 245, 240);
            status.Font = new Font("Segoe UI", 10F, FontStyle.Regular);
            status.AutoEllipsis = true;
            status.Location = new Point(28, 132);
            status.Size = new Size(414, 24);
            border.Controls.Add(status);

            ProgressBar bar = new ProgressBar();
            bar.Style = ProgressBarStyle.Marquee;
            bar.MarqueeAnimationSpeed = 32;
            bar.Location = new Point(28, 166);
            bar.Size = new Size(414, 8);
            border.Controls.Add(bar);

            Label hint = new Label();
            hint.Text = "Data, settings and API keys stay in this folder's data directory.";
            hint.ForeColor = Color.FromArgb(130, 170, 162);
            hint.Font = new Font("Segoe UI", 8.5F, FontStyle.Regular);
            hint.AutoSize = true;
            hint.Location = new Point(28, 214);
            border.Controls.Add(hint);

            _form = form;
            _statusLabel = status;
            _logoBox = logo;

            try
            {
                Region old = form.Region;
                System.Drawing.Drawing2D.GraphicsPath path = new System.Drawing.Drawing2D.GraphicsPath();
                int radius = 18;
                Rectangle bounds = new Rectangle(0, 0, form.Width, form.Height);
                path.AddArc(bounds.X, bounds.Y, radius, radius, 180, 90);
                path.AddArc(bounds.Right - radius, bounds.Y, radius, radius, 270, 90);
                path.AddArc(bounds.Right - radius, bounds.Bottom - radius, radius, radius, 0, 90);
                path.AddArc(bounds.X, bounds.Bottom - radius, radius, radius, 90, 90);
                path.CloseFigure();
                form.Region = new Region(path);
                if (old != null) old.Dispose();
            }
            catch { }
        }

        private void SetStatus(string text)
        {
            try
            {
                if (_form != null && _form.IsHandleCreated && !_form.IsDisposed)
                {
                    _form.BeginInvoke(new Action(delegate
                    {
                        if (_statusLabel != null && !_statusLabel.IsDisposed) _statusLabel.Text = text;
                    }));
                }
            }
            catch { }
        }

        private void StartupWorker()
        {
            try
            {
                Directory.CreateDirectory(_dataDir);
                Directory.CreateDirectory(Path.Combine(_dataDir, "storage"));
                Directory.CreateDirectory(_logsDir);
                Directory.CreateDirectory(_updatesDir);
                Directory.CreateDirectory(_updateDir);
                CleanupLeftovers();
                _pendingUpdate = ReadJsonObject(_pendingFile);

                SetStatus("Checking installation files…");
                if (!File.Exists(_versionFile))
                    throw new InvalidOperationException("The application files are missing. Download a fresh ZIP from the releases page.");
                if (!File.Exists(_backendExe))
                    throw new InvalidOperationException("The application files are incomplete. Download a fresh ZIP from the releases page.");
                if (!File.Exists(Path.Combine(_frontendDir, "dashboard.html")) ||
                    !Directory.Exists(Path.Combine(_frontendDir, "_next", "static")))
                    throw new InvalidOperationException("The interface files are incomplete. Download a fresh ZIP from the releases page.");
                _version = ReadVersion(_versionFile);
                if (_version == null)
                    throw new InvalidOperationException("The application version file is invalid.");

                EnsureDefaultConfig();
                Log("Starting JobTracker " + _version + " from " + _root + " (data: " + _dataDir + ")");

                _backendPort = FindFreePort(_preferredBackendPort);
                _frontendPort = _backendPort;

                SetStatus("Starting the local service…");
                StartBackend();
                if (!WaitForUrl("http://127.0.0.1:" + _backendPort + "/dashboard", _backendProcess, 120000))
                {
                    string detail = _backendProcess != null && _backendProcess.HasExited
                        ? "The service stopped during startup (exit " + _backendProcess.ExitCode + ")."
                        : "The service did not respond in time.";
                    throw new InvalidOperationException(detail + " See data\\logs\\backend.log.");
                }

                _url = "http://127.0.0.1:" + _backendPort + "/dashboard";
                WriteRuntime();
                Log("Ready at " + _url + " (single loopback port " + _backendPort + ")");

                bool wasUpdate = _pendingUpdate != null;
                if (wasUpdate) CompletePendingUpdate();

                BeginInvoke(delegate
                {
                    SetupTray();
                    _form.Hide();
                    if (!_noBrowser) OpenUrl(_url);
                    StartTimer();
                });
            }
            catch (Exception error)
            {
                Log("Startup failed: " + error.Message);
                if (_pendingUpdate != null)
                {
                    TryRollbackPending("The new version failed to start: " + error.Message);
                }
                else
                {
                    StopChildren();
                    ShowFatal("JobTracker could not start.\n\n" + error.Message +
                        "\n\nYour data is safe in:\n" + _dataDir +
                        "\n\nLogs: " + _logsDir);
                }
            }
        }

        private void BeginInvoke(Action action)
        {
            try
            {
                if (_form != null && _form.IsHandleCreated && !_form.IsDisposed)
                    _form.BeginInvoke(action);
            }
            catch { }
        }

        private void ShowFatal(string message)
        {
            BeginInvoke(delegate
            {
                _exiting = true;
                try { if (_tray != null) { _tray.Visible = false; _tray.Dispose(); } } catch { }
                MessageBox.Show(message, "JobTracker", MessageBoxButtons.OK, MessageBoxIcon.Error);
                try { _form.Close(); } catch { }
            });
        }

        private void EnsureDefaultConfig()
        {
            string envPath = Path.Combine(_dataDir, ".env");
            string template = Path.Combine(_appDir, "config.example.env");
            if (!File.Exists(envPath) && File.Exists(template))
            {
                File.Copy(template, envPath, false);
            }
        }

        private string ReadVersion(string path)
        {
            try
            {
                Dictionary<string, object> data = ReadJsonObject(path);
                if (data == null || !data.ContainsKey("version")) return null;
                string value = Convert.ToString(data["version"]).Trim();
                if (value.StartsWith("v") || value.StartsWith("V")) value = value.Substring(1);
                int[] parts = ParseVersion(value);
                return parts == null ? null : value;
            }
            catch { return null; }
        }

        private static int[] ParseVersion(string value)
        {
            if (string.IsNullOrEmpty(value)) return null;
            string[] parts = value.Split('.');
            if (parts.Length != 3) return null;
            int[] numbers = new int[3];
            for (int i = 0; i < 3; i++)
            {
                int parsed;
                if (!int.TryParse(parts[i], out parsed) || parsed < 0) return null;
                numbers[i] = parsed;
            }
            return numbers;
        }

        private static bool IsNewer(string candidate, string current)
        {
            int[] left = ParseVersion(candidate);
            int[] right = ParseVersion(current);
            if (left == null || right == null) return false;
            for (int i = 0; i < 3; i++)
            {
                if (left[i] > right[i]) return true;
                if (left[i] < right[i]) return false;
            }
            return false;
        }

        private Dictionary<string, string> BuildChildEnvironment()
        {
            Dictionary<string, string> env = new Dictionary<string, string>();
            env["JOBAPPLIES_APP_ROOT"] = _root;
            env["JOBAPPLIES_DATA_DIR"] = _dataDir;
            env["JOBAPPLIES_APP_VERSION"] = _version;
            env["DATABASE_URL"] = "sqlite:///" + Path.Combine(_dataDir, "jobappliestracker.db").Replace('\\', '/');
            env["STORAGE_DIR"] = Path.Combine(_dataDir, "storage");
            env["CORS_ORIGINS"] = "http://127.0.0.1:" + _backendPort + ",http://localhost:" + _backendPort;
            env["JOBAPPLIES_FRONTEND_DIR"] = _frontendDir;
            env["JOBAPPLIES_ORIGIN"] = "http://127.0.0.1:" + _backendPort;
            env["JOBAPPLIES_HOST"] = "127.0.0.1";
            env["PYTHONUNBUFFERED"] = "1";
            env["PYTHONIOENCODING"] = "utf-8";
            env["PYTHONUTF8"] = "1";
            return env;
        }

        private ProcessStartInfo ChildStartInfo(string exe, string arguments, string workingDir, string[][] extraEnv)
        {
            ProcessStartInfo info = new ProcessStartInfo(exe, arguments);
            info.WorkingDirectory = workingDir;
            info.UseShellExecute = false;
            info.CreateNoWindow = true;
            info.RedirectStandardOutput = true;
            info.RedirectStandardError = true;
            Dictionary<string, string> env = BuildChildEnvironment();
            foreach (KeyValuePair<string, string> pair in env) info.EnvironmentVariables[pair.Key] = pair.Value;
            if (extraEnv != null)
            {
                foreach (string[] pair in extraEnv) info.EnvironmentVariables[pair[0]] = pair[1];
            }
            return info;
        }

        private void RunDatabaseInit()
        {
            ProcessStartInfo info = ChildStartInfo(_backendExe, "--init", _backendDir, null);
            StringBuilder output = new StringBuilder();
            Action<string> capture = delegate(string line)
            {
                lock (output) output.AppendLine(line);
            };
            using (JobChildProcess process = SpawnProcessInJob(info, capture, capture, "backend --init"))
            {
                bool finished = process.WaitForExit(180000);
                if (!finished)
                {
                    KillProcessTree(process);
                    throw new InvalidOperationException("Database preparation timed out. See data\\logs\\launcher.log.");
                }
                process.WaitForExit();
                process.WaitForReaders(5000);
                string text = "";
                lock (output) text = output.ToString();
                AppendLog("backend.log", text);
                if (process.ExitCode != 0)
                {
                    string tail = text.Length > 600 ? text.Substring(text.Length - 600) : text;
                    throw new InvalidOperationException("Database preparation failed (exit " + process.ExitCode + ").\n" + tail.Trim());
                }
            }
        }

        private void StartBackend()
        {
            ProcessStartInfo info = ChildStartInfo(_backendExe, "", _backendDir,
                new string[][] { new string[] { "JOBAPPLIES_PORT", _backendPort.ToString() } });
            _backendProcess = StartLoggedProcess(info, "backend.log");
        }

        private JobChildProcess StartLoggedProcess(ProcessStartInfo info, string logFile)
        {
            return SpawnProcessInJob(
                info,
                delegate(string line) { AppendLog(logFile, line); },
                delegate(string line) { AppendLog(logFile, line); },
                "backend service");
        }

        private JobChildProcess SpawnProcessInJob(ProcessStartInfo info, Action<string> stdout, Action<string> stderr, string label)
        {
            if (_jobHandle == IntPtr.Zero)
                throw new InvalidOperationException("Launcher job object is unavailable; refusing to start " + label + " without containment.");
            try
            {
                return JobChildProcess.Start(_jobHandle, info, stdout, stderr);
            }
            catch (Exception error)
            {
                Log("Could not start " + label + " inside launcher job object: " + error.Message);
                throw new InvalidOperationException("Could not start " + label + " safely: " + error.Message, error);
            }
        }

        private static int FindFreePort(int preferred)
        {
            if (preferred > 0 && IsPortFree(preferred)) return preferred;
            TcpListener listener = new TcpListener(IPAddress.Loopback, 0);
            try
            {
                listener.Start();
                return ((IPEndPoint)listener.LocalEndpoint).Port;
            }
            finally
            {
                try { listener.Stop(); } catch { }
            }
        }

        private static bool IsPortFree(int port)
        {
            TcpListener listener = null;
            try
            {
                listener = new TcpListener(IPAddress.Loopback, port);
                listener.Start();
                return true;
            }
            catch { return false; }
            finally
            {
                if (listener != null) { try { listener.Stop(); } catch { } }
            }
        }

        private static bool WaitForUrl(string url, JobChildProcess process, int timeoutMs)
        {
            Stopwatch watch = Stopwatch.StartNew();
            while (watch.ElapsedMilliseconds < timeoutMs)
            {
                if (process != null && process.HasExited) return false;
                if (ProbeUrl(url)) return true;
                Thread.Sleep(50);
            }
            return false;
        }

        private static bool ProbeUrl(string url)
        {
            try
            {
                HttpWebRequest request = (HttpWebRequest)WebRequest.Create(url);
                request.Proxy = null;
                request.Timeout = 3000;
                request.ReadWriteTimeout = 3000;
                request.AllowAutoRedirect = true;
                using (HttpWebResponse response = (HttpWebResponse)request.GetResponse())
                {
                    int code = (int)response.StatusCode;
                    return code >= 200 && code < 400;
                }
            }
            catch { return false; }
        }

        private void WriteRuntime()
        {
            Dictionary<string, object> runtime = new Dictionary<string, object>();
            runtime["pid"] = Process.GetCurrentProcess().Id;
            runtime["url"] = _url;
            runtime["backendUrl"] = "http://127.0.0.1:" + _backendPort;
            runtime["frontendPort"] = _frontendPort;
            runtime["backendPort"] = _backendPort;
            runtime["version"] = _version;
            runtime["dataDir"] = _dataDir;
            runtime["startedAt"] = DateTime.UtcNow.ToString("o");
            WriteJsonAtomic(_runtimeFile, runtime);
        }

        private void SetupTray()
        {
            if (_tray != null) return;
            ContextMenuStrip menu = new ContextMenuStrip();
            menu.Items.Add("Open JobTracker", null, delegate { OpenUrl(_url); });
            menu.Items.Add("Open data folder", null, delegate
            {
                try { Process.Start(new ProcessStartInfo(_dataDir) { UseShellExecute = true }); } catch { }
            });
            menu.Items.Add("Check for updates", null, delegate { OpenUrl(_url.Replace("/dashboard", "/settings#updates")); });
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("Stop and exit", null, delegate { InitiateExit(0); });
            _tray = new NotifyIcon();
            try { _tray.Icon = Icon.ExtractAssociatedIcon(_exePath); } catch { _tray.Icon = SystemIcons.Application; }
            _tray.Text = "JobTracker v" + _version;
            _tray.ContextMenuStrip = menu;
            _tray.Visible = true;
            _tray.DoubleClick += delegate { OpenUrl(_url); };
            _tray.ShowBalloonTip(2500, "JobTracker is running", "Open JobTracker from the tray icon or your browser. Data is stored in " + _dataDir, ToolTipIcon.Info);
        }

        private void StartTimer()
        {
            _timer = new System.Windows.Forms.Timer();
            _timer.Interval = 900;
            _timer.Tick += delegate { OnTimerTick(); };
            _timer.Start();
        }

        private void OnTimerTick()
        {
            if (_exiting) return;
            if (_shutdownEvent != null)
            {
                try
                {
                    if (_shutdownEvent.WaitOne(0))
                    {
                        InitiateExit(0);
                        return;
                    }
                }
                catch { }
            }
            if (!_busy && File.Exists(_applyRequestFile))
            {
                _busy = true;
                SetStatus("Installing update…");
                ThreadPool.QueueUserWorkItem(delegate { ApplyUpdateRequest(); });
                return;
            }
            if (_backendProcess != null && _backendProcess.HasExited)
            {
                Log("A JobTracker service stopped unexpectedly.");
                try
                {
                    if (_tray != null) _tray.ShowBalloonTip(3000, "JobTracker stopped", "A local service exited unexpectedly. Open JobTracker to restart it.", ToolTipIcon.Warning);
                }
                catch { }
                InitiateExit(1);
            }
        }

        private void OpenUrl(string url)
        {
            try { Process.Start(new ProcessStartInfo(url) { UseShellExecute = true }); } catch { }
        }

        private void InitiateExit(int code)
        {
            if (_exiting) return;
            _exiting = true;
            if (_timer != null) { try { _timer.Stop(); _timer.Dispose(); } catch { } }
            if (_tray != null) { try { _tray.Visible = false; _tray.Dispose(); } catch { } _tray = null; }
            StopChildren();
            try { if (File.Exists(_runtimeFile)) File.Delete(_runtimeFile); } catch { }
            Log("Launcher stopped.");
            Environment.ExitCode = code;
            try { if (_form != null && !_form.IsDisposed) _form.Close(); } catch { }
        }

        private void StopChildren()
        {
            lock (_childLock)
            {
                bool jobTerminated = false;
                if (_jobHandle != IntPtr.Zero)
                {
                    jobTerminated = NativeJob.TerminateJob(_jobHandle);
                    if (!jobTerminated)
                        Log("Could not terminate backend job object: " + new Win32Exception(Marshal.GetLastWin32Error()).Message);
                }
                JobChildProcess process = _backendProcess;
                _backendProcess = null;
                if (process != null)
                {
                    try
                    {
                        bool exited = process.WaitForExit(jobTerminated ? 5000 : 0);
                        if (!exited)
                        {
                            KillTree(process.Id);
                            process.WaitForExit(5000);
                        }
                        process.WaitForReaders(2000);
                    }
                    catch { }
                    try { process.Dispose(); } catch { }
                }
            }
        }

        private void KillProcessTree(JobChildProcess process)
        {
            if (process == null) return;
            try
            {
                if (!process.HasExited)
                {
                    KillTree(process.Id);
                    process.WaitForExit(5000);
                }
                process.WaitForReaders(2000);
            }
            catch { }
            try { process.Dispose(); } catch { }
        }

        private static void KillTree(int pid)
        {
            try
            {
                ProcessStartInfo info = new ProcessStartInfo("taskkill", "/PID " + pid + " /T /F");
                info.UseShellExecute = false;
                info.CreateNoWindow = true;
                info.RedirectStandardOutput = true;
                info.RedirectStandardError = true;
                using (Process killer = Process.Start(info))
                {
                    try { killer.StandardOutput.ReadToEnd(); } catch { }
                    try { killer.StandardError.ReadToEnd(); } catch { }
                    killer.WaitForExit(10000);
                }
            }
            catch { }
        }

        // ------------------------------------------------------------------
        // Update application and rollback
        // ------------------------------------------------------------------

        private void ApplyUpdateRequest()
        {
            string stageDir = null;
            string backupDir = null;
            string oldVersion = _version;
            string newVersion = null;
            string renamedExe = null;
            bool appMoved = false;
            bool newAppMoved = false;
            bool exeSwapped = false;
            bool backupExeCopied = false;
            try
            {
                Dictionary<string, object> request = ReadJsonObject(_applyRequestFile);
                if (request == null) throw new InvalidOperationException("Update request is unreadable.");
                newVersion = Convert.ToString(request.ContainsKey("version") ? request["version"] : "").Trim();
                string tag = Convert.ToString(request.ContainsKey("tag") ? request["tag"] : "").Trim();
                string sha256 = Convert.ToString(request.ContainsKey("sha256") ? request["sha256"] : "").Trim();
                stageDir = Path.GetFullPath(Convert.ToString(request.ContainsKey("stage") ? request["stage"] : ""));
                ValidateStagedUpdate(stageDir, newVersion, tag, sha256);

                string payloadDir = Path.Combine(stageDir, "payload");
                string stagedApp = Path.Combine(payloadDir, "app");
                string stagedExe = Path.Combine(payloadDir, "JobTracker.exe");
                string token = DateTime.UtcNow.ToString("yyyyMMddHHmmssfff");
                backupDir = Path.Combine(_updatesDir, "backup-" + oldVersion + "-" + token);
                Directory.CreateDirectory(backupDir);

                Log("Applying update " + oldVersion + " -> " + newVersion);
                StopChildren();
                Thread.Sleep(350);

                string backupExe = Path.Combine(backupDir, "JobTracker.exe.old");
                File.Copy(_exePath, backupExe, true);
                backupExeCopied = true;

                Directory.Move(_appDir, Path.Combine(backupDir, "app"));
                appMoved = true;

                Directory.Move(stagedApp, _appDir);
                newAppMoved = true;

                renamedExe = Path.Combine(_root, "JobTracker.exe.running-old-" + token);
                File.Move(_exePath, renamedExe);
                File.Copy(stagedExe, _exePath, true);
                exeSwapped = true;

                foreach (string doc in new string[] { "README.md", "LICENSE", "THIRD_PARTY_NOTICES.md" })
                {
                    string source = Path.Combine(payloadDir, doc);
                    if (File.Exists(source))
                    {
                        try { File.Copy(source, Path.Combine(_root, doc), true); } catch { }
                    }
                }

                Dictionary<string, object> pending = new Dictionary<string, object>();
                pending["oldVersion"] = oldVersion;
                pending["newVersion"] = newVersion;
                pending["backupDir"] = backupDir;
                pending["stageDir"] = stageDir;
                pending["args"] = _args;
                pending["createdAt"] = DateTime.UtcNow.ToString("o");
                WriteJsonAtomic(_pendingFile, pending);
                try { File.Delete(_applyRequestFile); } catch { }
                Log("Update files swapped; relaunching version " + newVersion);
                RelaunchOnUi(_exePath);
            }
            catch (Exception error)
            {
                Log("Update swap failed: " + error.Message);
                try
                {
                    StopChildren();
                    if (newAppMoved && Directory.Exists(_appDir)) Directory.Delete(_appDir, true);
                    if (appMoved)
                    {
                        string backupApp = Path.Combine(backupDir, "app");
                        if (Directory.Exists(backupApp) && !Directory.Exists(_appDir)) Directory.Move(backupApp, _appDir);
                    }
                    if (exeSwapped)
                    {
                        try { if (File.Exists(_exePath)) File.Delete(_exePath); } catch { }
                        string backupExe = Path.Combine(backupDir, "JobTracker.exe.old");
                        if (backupExeCopied && File.Exists(backupExe)) File.Copy(backupExe, _exePath, true);
                    }
                    if (renamedExe != null && File.Exists(renamedExe) && File.Exists(_exePath)) { /* leave running-old for cleanup */ }
                }
                catch (Exception rollbackError)
                {
                    Log("Immediate rollback error: " + rollbackError.Message);
                }
                try { if (File.Exists(_applyRequestFile)) File.Delete(_applyRequestFile); } catch { }
                try { if (File.Exists(_pendingFile)) File.Delete(_pendingFile); } catch { }
                WriteUpdateError("The update could not be applied. Version " + oldVersion + " was kept and your data is safe.");
                _busy = false;
                try { RelaunchOnUi(_exePath); } catch { }
            }
        }

        private void ValidateStagedUpdate(string stageDir, string version, string tag, string sha256)
        {
            int[] parsed = ParseVersion(version);
            if (parsed == null) throw new InvalidOperationException("Invalid update version.");
            if (string.IsNullOrEmpty(_version) || !IsNewer(version, _version))
                throw new InvalidOperationException("Update rejected: downgrades and same-version reinstalls are blocked.");
            if (tag != "v" + version) throw new InvalidOperationException("Update tag does not match version.");
            if (sha256.Length != 64) throw new InvalidOperationException("Update digest is invalid.");
            string updatesRoot = Path.GetFullPath(_updatesDir).TrimEnd('\\') + "\\";
            string fullStage = Path.GetFullPath(stageDir).TrimEnd('\\');
            if (!fullStage.StartsWith(updatesRoot, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("Update stage is outside the updates folder.");

            Dictionary<string, object> ready = ReadJsonObject(Path.Combine(fullStage, "ready.json"));
            if (ready == null) throw new InvalidOperationException("Update stage is missing ready.json.");
            if (Convert.ToString(ready.ContainsKey("version") ? ready["version"] : "") != version ||
                !string.Equals(Convert.ToString(ready.ContainsKey("sha256") ? ready["sha256"] : ""), sha256, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("Update stage metadata does not match the request.");

            string payload = Path.Combine(fullStage, "payload");
            Dictionary<string, object> appVersion = ReadJsonObject(Path.Combine(payload, "app", "version.json"));
            if (appVersion == null) throw new InvalidOperationException("Update payload has no version metadata.");
            if (Convert.ToString(appVersion.ContainsKey("version") ? appVersion["version"] : "") != version ||
                Convert.ToString(appVersion.ContainsKey("platform") ? appVersion["platform"] : "") != "windows-x64")
                throw new InvalidOperationException("Update payload version or platform mismatch.");

            string frontend = Path.Combine(payload, "app", "frontend");
            bool staticFrontend = File.Exists(Path.Combine(frontend, "dashboard.html"));
            List<string> executables = new List<string>
            {
                Path.Combine(payload, "JobTracker.exe"),
                Path.Combine(payload, "app", "backend", "jat-backend.exe")
            };
            if (!staticFrontend) executables.Add(Path.Combine(frontend, "node.exe"));
            foreach (string executable in executables)
            {
                if (!File.Exists(executable)) throw new InvalidOperationException("Update payload is missing an executable.");
                using (FileStream stream = File.OpenRead(executable))
                {
                    int first = stream.ReadByte();
                    int second = stream.ReadByte();
                    if (first != 'M' || second != 'Z') throw new InvalidOperationException("Update payload contains an invalid executable.");
                }
            }
            if (staticFrontend)
            {
                if (!Directory.Exists(Path.Combine(frontend, "_next", "static")))
                    throw new InvalidOperationException("Update payload is incomplete: missing static interface assets");
            }
            else
            {
                foreach (string required in new string[]
                {
                    Path.Combine(frontend, "server.js"),
                    Path.Combine(frontend, "apps", "web", ".next", "BUILD_ID")
                })
                {
                    if (!File.Exists(required)) throw new InvalidOperationException("Update payload is incomplete: missing " + Path.GetFileName(required));
                }
            }
            if (!File.Exists(Path.Combine(payload, "app", "config.example.env")))
                throw new InvalidOperationException("Update payload is incomplete: missing config.example.env");
        }

        private void RelaunchOnUi(string executable)
        {
            BeginInvoke(delegate
            {
                _exiting = true;
                if (_timer != null) { try { _timer.Stop(); _timer.Dispose(); } catch { } }
                if (_tray != null) { try { _tray.Visible = false; _tray.Dispose(); } catch { } _tray = null; }
                try { if (File.Exists(_runtimeFile)) File.Delete(_runtimeFile); } catch { }
                StopChildren();
                ReleaseMutex();
                try
                {
                    string[] launchArgs = _relaunchArgs != null ? _relaunchArgs : _args;
                    ProcessStartInfo info = new ProcessStartInfo(executable, JoinArgs(launchArgs));
                    info.WorkingDirectory = _root;
                    info.UseShellExecute = false;
                    Process.Start(info);
                }
                catch (Exception error)
                {
                    Log("Could not relaunch: " + error.Message);
                }
                try { if (_form != null && !_form.IsDisposed) _form.Close(); } catch { }
            });
        }

        private void CompletePendingUpdate()
        {
            try
            {
                string oldVersion = Convert.ToString(_pendingUpdate.ContainsKey("oldVersion") ? _pendingUpdate["oldVersion"] : "?");
                string newVersion = Convert.ToString(_pendingUpdate.ContainsKey("newVersion") ? _pendingUpdate["newVersion"] : _version);
                string backupDir = Convert.ToString(_pendingUpdate.ContainsKey("backupDir") ? _pendingUpdate["backupDir"] : "");
                string stageDir = Convert.ToString(_pendingUpdate.ContainsKey("stageDir") ? _pendingUpdate["stageDir"] : "");
                Log("Update completed: " + oldVersion + " -> " + newVersion + " started successfully.");
                if (File.Exists(_pendingFile)) File.Delete(_pendingFile);
                _pendingUpdate = null;
                Thread cleanup = new Thread(delegate()
                {
                    try
                    {
                        if (!string.IsNullOrEmpty(backupDir) && Directory.Exists(backupDir))
                        {
                            string updatesRoot = Path.GetFullPath(_updatesDir).TrimEnd('\\') + "\\";
                            if (Path.GetFullPath(backupDir).StartsWith(updatesRoot, StringComparison.OrdinalIgnoreCase))
                                Directory.Delete(backupDir, true);
                        }
                        if (!string.IsNullOrEmpty(stageDir) && Directory.Exists(stageDir))
                        {
                            string updatesRoot = Path.GetFullPath(_updatesDir).TrimEnd('\\') + "\\";
                            if (Path.GetFullPath(stageDir).StartsWith(updatesRoot, StringComparison.OrdinalIgnoreCase))
                                Directory.Delete(stageDir, true);
                        }
                    }
                    catch { }
                });
                cleanup.IsBackground = true;
                cleanup.Start();
            }
            catch (Exception error)
            {
                Log("Pending cleanup warning: " + error.Message);
            }
        }

        private void TryRollbackPending(string reason)
        {
            try
            {
                StopChildren();
                string backupDir = Convert.ToString(_pendingUpdate.ContainsKey("backupDir") ? _pendingUpdate["backupDir"] : "");
                if (string.IsNullOrEmpty(backupDir) || !Directory.Exists(backupDir))
                    throw new InvalidOperationException("Backup folder is missing.");
                string backupApp = Path.Combine(backupDir, "app");
                string backupExe = Path.Combine(backupDir, "JobTracker.exe.old");
                if (!Directory.Exists(backupApp) || !File.Exists(backupExe))
                    throw new InvalidOperationException("Backup files are incomplete.");

                string token = DateTime.UtcNow.ToString("yyyyMMddHHmmssfff");
                string failedApp = Path.Combine(_root, "app.failed-" + token);
                if (Directory.Exists(_appDir)) Directory.Move(_appDir, failedApp);
                Directory.Move(backupApp, _appDir);

                string failedExe = Path.Combine(_root, "JobTracker.exe.failed-" + token);
                if (File.Exists(_exePath)) File.Move(_exePath, failedExe);
                File.Copy(backupExe, _exePath, true);
                try { if (File.Exists(_pendingFile)) File.Delete(_pendingFile); } catch { }
                WriteUpdateError("The new version failed to start and was rolled back. " + reason);
                Log("Rolled back to " + Convert.ToString(_pendingUpdate.ContainsKey("oldVersion") ? _pendingUpdate["oldVersion"] : "previous version"));
                List<string> originalArgs = new List<string>();
                object rawArgs = _pendingUpdate.ContainsKey("args") ? _pendingUpdate["args"] : null;
                IEnumerable enumerable = rawArgs as IEnumerable;
                if (rawArgs is string) originalArgs.Add((string)rawArgs);
                else if (enumerable != null)
                {
                    foreach (object item in enumerable) originalArgs.Add(Convert.ToString(item));
                }
                if (originalArgs.Count == 0) originalArgs.AddRange(_args);
                _relaunchArgs = originalArgs.ToArray();
                _pendingUpdate = null;
                RelaunchOnUi(_exePath);
            }
            catch (Exception error)
            {
                Log("Rollback failed: " + error.Message);
                ShowFatal("The update failed and could not be rolled back automatically.\n\n" +
                    reason + "\n\n" + error.Message + "\n\nDownload a fresh ZIP from the releases page and copy the data folder to keep your records.");
            }
        }

        private string[] _relaunchArgs;

        private void WriteUpdateError(string message)
        {
            try
            {
                Dictionary<string, object> payload = new Dictionary<string, object>();
                payload["message"] = message;
                payload["at"] = DateTime.UtcNow.ToString("o");
                WriteJsonAtomic(Path.Combine(_updateDir, "last-error.json"), payload);
            }
            catch { }
        }

        private void CleanupLeftovers()
        {
            try
            {
                foreach (string directory in Directory.GetDirectories(_root, "app.failed-*"))
                {
                    try { Directory.Delete(directory, true); } catch { }
                }
                foreach (string file in Directory.GetFiles(_root, "JobTracker.exe.running-old-*"))
                {
                    try { File.Delete(file); } catch { }
                }
                foreach (string file in Directory.GetFiles(_root, "JobTracker.exe.failed-*"))
                {
                    try { File.Delete(file); } catch { }
                }
            }
            catch { }
        }

        // ------------------------------------------------------------------
        // Helpers
        // ------------------------------------------------------------------

        private static string JoinArgs(string[] arguments)
        {
            if (arguments == null) return "";
            StringBuilder builder = new StringBuilder();
            foreach (string argument in arguments)
            {
                if (builder.Length > 0) builder.Append(' ');
                string value = argument ?? "";
                if (value.Length > 0 && value.IndexOfAny(new char[] { ' ', '\t', '"' }) < 0)
                {
                    builder.Append(value);
                }
                else
                {
                    builder.Append('"');
                    int backslashes = 0;
                    foreach (char character in value)
                    {
                        if (character == '\\') backslashes++;
                        else if (character == '"')
                        {
                            builder.Append('\\', backslashes * 2 + 1);
                            builder.Append('"');
                            backslashes = 0;
                        }
                        else
                        {
                            if (backslashes > 0) { builder.Append('\\', backslashes); backslashes = 0; }
                            builder.Append(character);
                        }
                    }
                    builder.Append('\\', backslashes * 2);
                    builder.Append('"');
                }
            }
            return builder.ToString();
        }

        private static string HashText(string value)
        {
            using (SHA256 sha = SHA256.Create())
            {
                byte[] bytes = sha.ComputeHash(Encoding.UTF8.GetBytes(value));
                StringBuilder builder = new StringBuilder();
                foreach (byte b in bytes) builder.Append(b.ToString("x2"));
                return builder.ToString().Substring(0, 24);
            }
        }

        private static JavaScriptSerializer Serializer()
        {
            JavaScriptSerializer serializer = new JavaScriptSerializer();
            serializer.MaxJsonLength = 4 * 1024 * 1024;
            return serializer;
        }

        private static Dictionary<string, object> ReadJsonObject(string path)
        {
            if (!File.Exists(path)) return null;
            string text = File.ReadAllText(path, Encoding.UTF8);
            if (string.IsNullOrWhiteSpace(text)) return null;
            return Serializer().Deserialize<Dictionary<string, object>>(text);
        }

        private static void WriteJsonAtomic(string path, object payload)
        {
            string directory = Path.GetDirectoryName(path);
            if (!string.IsNullOrEmpty(directory)) Directory.CreateDirectory(directory);
            string temporary = path + ".tmp-" + Process.GetCurrentProcess().Id;
            File.WriteAllText(temporary, Serializer().Serialize(payload), new UTF8Encoding(false));
            if (File.Exists(path)) File.Delete(path);
            File.Move(temporary, path);
        }

        private static int ToInt(object value, int fallback)
        {
            try { return Convert.ToInt32(value); } catch { return fallback; }
        }

        private void AppendLog(string fileName, string line)
        {
            try
            {
                string path = Path.Combine(_logsDir, fileName);
                lock (_logLock)
                {
                    File.AppendAllText(path, DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + " " + line + Environment.NewLine, Encoding.UTF8);
                }
            }
            catch { }
        }

        private void Log(string message)
        {
            AppendLog("launcher.log", message);
        }
    }

    internal static class NativeMethods
    {
        internal const uint HANDLE_FLAG_INHERIT = 0x00000001;
        internal const uint JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000;
        internal const int JobObjectExtendedLimitInformation = 9;
        internal const uint GENERIC_READ = 0x80000000;
        internal const uint FILE_SHARE_READ = 0x00000001;
        internal const uint FILE_SHARE_WRITE = 0x00000002;
        internal const uint OPEN_EXISTING = 3;
        internal const uint STARTF_USESTDHANDLES = 0x00000100;
        internal const uint CREATE_NO_WINDOW = 0x08000000;
        internal const uint CREATE_UNICODE_ENVIRONMENT = 0x00000400;
        internal const uint EXTENDED_STARTUPINFO_PRESENT = 0x00080000;
        internal const uint WAIT_OBJECT_0 = 0x00000000;
        internal const uint WAIT_FAILED = 0xFFFFFFFF;
        internal const uint INFINITE = 0xFFFFFFFF;
        internal const uint STILL_ACTIVE = 259;
        internal static readonly IntPtr PROC_THREAD_ATTRIBUTE_HANDLE_LIST = new IntPtr(0x00020002);
        internal static readonly IntPtr PROC_THREAD_ATTRIBUTE_JOB_LIST = new IntPtr(0x0002000D);
        internal static readonly IntPtr INVALID_HANDLE_VALUE = new IntPtr(-1);

        [StructLayout(LayoutKind.Sequential)]
        internal struct SECURITY_ATTRIBUTES
        {
            public int nLength;
            public IntPtr lpSecurityDescriptor;
            [MarshalAs(UnmanagedType.Bool)] public bool bInheritHandle;
        }

        [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
        internal struct STARTUPINFO
        {
            public int cb;
            public IntPtr lpReserved;
            public IntPtr lpDesktop;
            public IntPtr lpTitle;
            public int dwX;
            public int dwY;
            public int dwXSize;
            public int dwYSize;
            public int dwXCountChars;
            public int dwYCountChars;
            public int dwFillAttribute;
            public int dwFlags;
            public short wShowWindow;
            public short cbReserved2;
            public IntPtr lpReserved2;
            public IntPtr hStdInput;
            public IntPtr hStdOutput;
            public IntPtr hStdError;
        }

        [StructLayout(LayoutKind.Sequential)]
        internal struct STARTUPINFOEX
        {
            public STARTUPINFO StartupInfo;
            public IntPtr lpAttributeList;
        }

        [StructLayout(LayoutKind.Sequential)]
        internal struct PROCESS_INFORMATION
        {
            public IntPtr hProcess;
            public IntPtr hThread;
            public int dwProcessId;
            public int dwThreadId;
        }

        [StructLayout(LayoutKind.Sequential)]
        internal struct JOBOBJECT_BASIC_LIMIT_INFORMATION
        {
            public long PerProcessUserTimeLimit;
            public long PerJobUserTimeLimit;
            public uint LimitFlags;
            public UIntPtr MinimumWorkingSetSize;
            public UIntPtr MaximumWorkingSetSize;
            public uint ActiveProcessLimit;
            public UIntPtr Affinity;
            public uint PriorityClass;
            public uint SchedulingClass;
        }

        [StructLayout(LayoutKind.Sequential)]
        internal struct IO_COUNTERS
        {
            public ulong ReadOperationCount;
            public ulong WriteOperationCount;
            public ulong OtherOperationCount;
            public ulong ReadTransferCount;
            public ulong WriteTransferCount;
            public ulong OtherTransferCount;
        }

        [StructLayout(LayoutKind.Sequential)]
        internal struct JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        {
            public JOBOBJECT_BASIC_LIMIT_INFORMATION BasicLimitInformation;
            public IO_COUNTERS IoInfo;
            public UIntPtr ProcessMemoryLimit;
            public UIntPtr JobMemoryLimit;
            public UIntPtr PeakProcessMemoryUsed;
            public UIntPtr PeakJobMemoryUsed;
        }

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        internal static extern IntPtr CreateJobObjectW(ref SECURITY_ATTRIBUTES lpJobAttributes, string lpName);

        [DllImport("kernel32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        internal static extern bool SetInformationJobObject(IntPtr hJob, int infoClass, ref JOBOBJECT_EXTENDED_LIMIT_INFORMATION info, uint infoLength);

        [DllImport("kernel32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        internal static extern bool TerminateJobObject(IntPtr hJob, uint exitCode);

        [DllImport("kernel32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        internal static extern bool IsProcessInJob(IntPtr processHandle, IntPtr jobHandle, [MarshalAs(UnmanagedType.Bool)] out bool result);

        [DllImport("kernel32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        internal static extern bool SetHandleInformation(IntPtr hObject, uint mask, uint flags);

        [DllImport("kernel32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        internal static extern bool CreatePipe(out IntPtr hReadPipe, out IntPtr hWritePipe, ref SECURITY_ATTRIBUTES lpPipeAttributes, uint bufferSize);

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        internal static extern IntPtr CreateFileW(string lpFileName, uint desiredAccess, uint shareMode, ref SECURITY_ATTRIBUTES lpSecurityAttributes,
            uint creationDisposition, uint flagsAndAttributes, IntPtr hTemplateFile);

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        internal static extern bool CreateProcessW(string lpApplicationName, StringBuilder lpCommandLine, IntPtr lpProcessAttributes, IntPtr lpThreadAttributes,
            [MarshalAs(UnmanagedType.Bool)] bool bInheritHandles, uint dwCreationFlags, IntPtr lpEnvironment, string lpCurrentDirectory,
            ref STARTUPINFOEX lpStartupInfo, out PROCESS_INFORMATION lpProcessInformation);

        [DllImport("kernel32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        internal static extern bool InitializeProcThreadAttributeList(IntPtr lpAttributeList, int dwAttributeCount, int dwFlags, ref IntPtr lpSize);

        [DllImport("kernel32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        internal static extern bool UpdateProcThreadAttribute(IntPtr lpAttributeList, uint dwFlags, IntPtr attribute, IntPtr lpValue, IntPtr cbSize,
            IntPtr lpPreviousValue, IntPtr lpReturnSize);

        [DllImport("kernel32.dll")]
        internal static extern void DeleteProcThreadAttributeList(IntPtr lpAttributeList);

        [DllImport("kernel32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        internal static extern bool TerminateProcess(IntPtr hProcess, uint exitCode);

        [DllImport("kernel32.dll", SetLastError = true)]
        internal static extern uint WaitForSingleObject(IntPtr hHandle, uint dwMilliseconds);

        [DllImport("kernel32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        internal static extern bool GetExitCodeProcess(IntPtr hProcess, out uint lpExitCode);

        [DllImport("kernel32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        internal static extern bool CloseHandle(IntPtr hObject);

        internal static string Win32Message(string operation, int error)
        {
            return operation + " failed: " + new Win32Exception(error).Message + " (win32 " + error + ")";
        }
    }

    internal static class NativeJob
    {
        public static IntPtr CreateKillOnCloseJob()
        {
            NativeMethods.SECURITY_ATTRIBUTES attributes = new NativeMethods.SECURITY_ATTRIBUTES();
            attributes.nLength = Marshal.SizeOf(typeof(NativeMethods.SECURITY_ATTRIBUTES));
            attributes.lpSecurityDescriptor = IntPtr.Zero;
            attributes.bInheritHandle = false;
            IntPtr job = NativeMethods.CreateJobObjectW(ref attributes, null);
            if (job == IntPtr.Zero)
            {
                int error = Marshal.GetLastWin32Error();
                throw new Win32Exception(error, NativeMethods.Win32Message("CreateJobObject", error));
            }
            try
            {
                if (!NativeMethods.SetHandleInformation(job, NativeMethods.HANDLE_FLAG_INHERIT, 0))
                {
                    int error = Marshal.GetLastWin32Error();
                    throw new Win32Exception(error, NativeMethods.Win32Message("SetHandleInformation(job)", error));
                }
                NativeMethods.JOBOBJECT_EXTENDED_LIMIT_INFORMATION info = new NativeMethods.JOBOBJECT_EXTENDED_LIMIT_INFORMATION();
                info.BasicLimitInformation.LimitFlags = NativeMethods.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
                uint length = (uint)Marshal.SizeOf(typeof(NativeMethods.JOBOBJECT_EXTENDED_LIMIT_INFORMATION));
                if (!NativeMethods.SetInformationJobObject(job, NativeMethods.JobObjectExtendedLimitInformation, ref info, length))
                {
                    int error = Marshal.GetLastWin32Error();
                    throw new Win32Exception(error, NativeMethods.Win32Message("SetInformationJobObject(KILL_ON_JOB_CLOSE)", error));
                }
                return job;
            }
            catch
            {
                NativeMethods.CloseHandle(job);
                throw;
            }
        }

        public static bool TerminateJob(IntPtr job)
        {
            if (job == IntPtr.Zero) return false;
            return NativeMethods.TerminateJobObject(job, 1);
        }
    }

    internal sealed class JobChildProcess : IDisposable
    {
        private IntPtr _processHandle;
        private readonly int _pid;
        private Thread _stdoutThread;
        private Thread _stderrThread;

        private JobChildProcess(IntPtr processHandle, int pid)
        {
            _processHandle = processHandle;
            _pid = pid;
        }

        public int Id { get { return _pid; } }

        public bool HasExited
        {
            get
            {
                IntPtr handle = _processHandle;
                if (handle == IntPtr.Zero) return true;
                uint result = NativeMethods.WaitForSingleObject(handle, 0);
                if (result == NativeMethods.WAIT_FAILED)
                    throw new Win32Exception(Marshal.GetLastWin32Error());
                return result == NativeMethods.WAIT_OBJECT_0;
            }
        }

        public int ExitCode
        {
            get
            {
                IntPtr handle = _processHandle;
                if (handle == IntPtr.Zero) throw new ObjectDisposedException("JobChildProcess");
                uint code;
                if (!NativeMethods.GetExitCodeProcess(handle, out code))
                    throw new Win32Exception(Marshal.GetLastWin32Error());
                return unchecked((int)code);
            }
        }

        public bool WaitForExit(int milliseconds)
        {
            IntPtr handle = _processHandle;
            if (handle == IntPtr.Zero) return true;
            uint result = NativeMethods.WaitForSingleObject(handle, (uint)milliseconds);
            if (result == NativeMethods.WAIT_FAILED)
                throw new Win32Exception(Marshal.GetLastWin32Error());
            return result == NativeMethods.WAIT_OBJECT_0;
        }

        public void WaitForExit()
        {
            IntPtr handle = _processHandle;
            if (handle == IntPtr.Zero) return;
            NativeMethods.WaitForSingleObject(handle, NativeMethods.INFINITE);
        }

        public void WaitForReaders(int milliseconds)
        {
            Thread stdout = _stdoutThread;
            if (stdout != null) stdout.Join(milliseconds);
            Thread stderr = _stderrThread;
            if (stderr != null) stderr.Join(milliseconds);
        }

        public void Dispose()
        {
            IntPtr handle = _processHandle;
            _processHandle = IntPtr.Zero;
            if (handle != IntPtr.Zero)
            {
                try { NativeMethods.CloseHandle(handle); } catch { }
            }
        }

        private void Terminate()
        {
            IntPtr handle = _processHandle;
            if (handle == IntPtr.Zero) return;
            try
            {
                NativeMethods.TerminateProcess(handle, 1);
                NativeMethods.WaitForSingleObject(handle, 5000);
            }
            catch { }
        }

        public static JobChildProcess Start(IntPtr jobHandle, ProcessStartInfo info, Action<string> stdoutSink, Action<string> stderrSink)
        {
            if (jobHandle == IntPtr.Zero)
                throw new InvalidOperationException("Job object handle is unavailable.");
            IntPtr readOut = IntPtr.Zero;
            IntPtr writeOut = IntPtr.Zero;
            IntPtr readErr = IntPtr.Zero;
            IntPtr writeErr = IntPtr.Zero;
            IntPtr stdinHandle = IntPtr.Zero;
            IntPtr attributeList = IntPtr.Zero;
            IntPtr jobArray = IntPtr.Zero;
            IntPtr handleArray = IntPtr.Zero;
            IntPtr envBlock = IntPtr.Zero;
            bool attributeListInitialized = false;
            NativeMethods.PROCESS_INFORMATION processInfo = new NativeMethods.PROCESS_INFORMATION();
            JobChildProcess child = null;
            try
            {
                NativeMethods.SECURITY_ATTRIBUTES inheritable = new NativeMethods.SECURITY_ATTRIBUTES();
                inheritable.nLength = Marshal.SizeOf(typeof(NativeMethods.SECURITY_ATTRIBUTES));
                inheritable.lpSecurityDescriptor = IntPtr.Zero;
                inheritable.bInheritHandle = true;

                if (!NativeMethods.CreatePipe(out readOut, out writeOut, ref inheritable, 0))
                    throw new Win32Exception(Marshal.GetLastWin32Error());
                if (!NativeMethods.SetHandleInformation(readOut, NativeMethods.HANDLE_FLAG_INHERIT, 0))
                    throw new Win32Exception(Marshal.GetLastWin32Error());
                if (!NativeMethods.CreatePipe(out readErr, out writeErr, ref inheritable, 0))
                    throw new Win32Exception(Marshal.GetLastWin32Error());
                if (!NativeMethods.SetHandleInformation(readErr, NativeMethods.HANDLE_FLAG_INHERIT, 0))
                    throw new Win32Exception(Marshal.GetLastWin32Error());
                stdinHandle = NativeMethods.CreateFileW("NUL", NativeMethods.GENERIC_READ,
                    NativeMethods.FILE_SHARE_READ | NativeMethods.FILE_SHARE_WRITE, ref inheritable,
                    NativeMethods.OPEN_EXISTING, 0, IntPtr.Zero);
                if (stdinHandle == NativeMethods.INVALID_HANDLE_VALUE)
                {
                    stdinHandle = IntPtr.Zero;
                    throw new Win32Exception(Marshal.GetLastWin32Error());
                }

                IntPtr size = IntPtr.Zero;
                NativeMethods.InitializeProcThreadAttributeList(IntPtr.Zero, 2, 0, ref size);
                if (size == IntPtr.Zero)
                    throw new Win32Exception(Marshal.GetLastWin32Error());
                attributeList = Marshal.AllocHGlobal(size);
                if (!NativeMethods.InitializeProcThreadAttributeList(attributeList, 2, 0, ref size))
                    throw new Win32Exception(Marshal.GetLastWin32Error());
                attributeListInitialized = true;

                jobArray = Marshal.AllocHGlobal(IntPtr.Size);
                Marshal.WriteIntPtr(jobArray, jobHandle);
                if (!NativeMethods.UpdateProcThreadAttribute(attributeList, 0, NativeMethods.PROC_THREAD_ATTRIBUTE_JOB_LIST,
                    jobArray, new IntPtr(IntPtr.Size), IntPtr.Zero, IntPtr.Zero))
                    throw new Win32Exception(Marshal.GetLastWin32Error());

                handleArray = Marshal.AllocHGlobal(IntPtr.Size * 3);
                Marshal.WriteIntPtr(handleArray, 0, stdinHandle);
                Marshal.WriteIntPtr(handleArray, IntPtr.Size, writeOut);
                Marshal.WriteIntPtr(handleArray, IntPtr.Size * 2, writeErr);
                if (!NativeMethods.UpdateProcThreadAttribute(attributeList, 0, NativeMethods.PROC_THREAD_ATTRIBUTE_HANDLE_LIST,
                    handleArray, new IntPtr(IntPtr.Size * 3), IntPtr.Zero, IntPtr.Zero))
                    throw new Win32Exception(Marshal.GetLastWin32Error());

                string commandLineText = QuoteArgument(info.FileName) +
                    (string.IsNullOrEmpty(info.Arguments) ? "" : " " + info.Arguments);
                StringBuilder commandLine = new StringBuilder(commandLineText, commandLineText.Length + 16);
                byte[] environmentBytes = BuildEnvironmentBlock(info.EnvironmentVariables);
                envBlock = Marshal.AllocHGlobal(environmentBytes.Length);
                Marshal.Copy(environmentBytes, 0, envBlock, environmentBytes.Length);

                NativeMethods.STARTUPINFOEX startup = new NativeMethods.STARTUPINFOEX();
                startup.StartupInfo.cb = Marshal.SizeOf(typeof(NativeMethods.STARTUPINFOEX));
                startup.StartupInfo.dwFlags = (int)NativeMethods.STARTF_USESTDHANDLES;
                startup.StartupInfo.hStdInput = stdinHandle;
                startup.StartupInfo.hStdOutput = writeOut;
                startup.StartupInfo.hStdError = writeErr;
                startup.lpAttributeList = attributeList;

                uint flags = NativeMethods.CREATE_UNICODE_ENVIRONMENT | NativeMethods.CREATE_NO_WINDOW |
                    NativeMethods.EXTENDED_STARTUPINFO_PRESENT;
                if (!NativeMethods.CreateProcessW(info.FileName, commandLine, IntPtr.Zero, IntPtr.Zero, true,
                    flags, envBlock, info.WorkingDirectory, ref startup, out processInfo))
                    throw new Win32Exception(Marshal.GetLastWin32Error());

                if (processInfo.hThread != IntPtr.Zero)
                {
                    NativeMethods.CloseHandle(processInfo.hThread);
                    processInfo.hThread = IntPtr.Zero;
                }
                CloseIfValid(ref stdinHandle);
                CloseIfValid(ref writeOut);
                CloseIfValid(ref writeErr);

                bool inJob;
                if (!NativeMethods.IsProcessInJob(processInfo.hProcess, jobHandle, out inJob) || !inJob)
                {
                    int error = Marshal.GetLastWin32Error();
                    throw new InvalidOperationException("Created process was not verified inside the launcher job object; terminating it." +
                        (error != 0 ? " " + NativeMethods.Win32Message("IsProcessInJob", error) : ""));
                }

                child = new JobChildProcess(processInfo.hProcess, processInfo.dwProcessId);
                processInfo.hProcess = IntPtr.Zero;
                IntPtr stdoutRead = readOut;
                readOut = IntPtr.Zero;
                child._stdoutThread = StartReader(stdoutRead, stdoutSink, "JobTracker backend stdout");
                IntPtr stderrRead = readErr;
                readErr = IntPtr.Zero;
                child._stderrThread = StartReader(stderrRead, stderrSink, "JobTracker backend stderr");
                return child;
            }
            catch
            {
                if (child != null)
                {
                    child.Terminate();
                    child.Dispose();
                }
                if (processInfo.hThread != IntPtr.Zero)
                {
                    NativeMethods.CloseHandle(processInfo.hThread);
                    processInfo.hThread = IntPtr.Zero;
                }
                if (processInfo.hProcess != IntPtr.Zero)
                {
                    NativeMethods.TerminateProcess(processInfo.hProcess, 1);
                    NativeMethods.WaitForSingleObject(processInfo.hProcess, 5000);
                    NativeMethods.CloseHandle(processInfo.hProcess);
                    processInfo.hProcess = IntPtr.Zero;
                }
                throw;
            }
            finally
            {
                if (attributeListInitialized) NativeMethods.DeleteProcThreadAttributeList(attributeList);
                if (attributeList != IntPtr.Zero) Marshal.FreeHGlobal(attributeList);
                if (jobArray != IntPtr.Zero) Marshal.FreeHGlobal(jobArray);
                if (handleArray != IntPtr.Zero) Marshal.FreeHGlobal(handleArray);
                if (envBlock != IntPtr.Zero) Marshal.FreeHGlobal(envBlock);
                CloseIfValid(ref stdinHandle);
                CloseIfValid(ref writeOut);
                CloseIfValid(ref writeErr);
                CloseIfValid(ref readOut);
                CloseIfValid(ref readErr);
            }
        }

        private static void CloseIfValid(ref IntPtr handle)
        {
            IntPtr value = handle;
            handle = IntPtr.Zero;
            if (value != IntPtr.Zero && value != NativeMethods.INVALID_HANDLE_VALUE)
            {
                try { NativeMethods.CloseHandle(value); } catch { }
            }
        }

        private static Thread StartReader(IntPtr readHandle, Action<string> sink, string name)
        {
            Action<string> output = sink ?? delegate(string line) { };
            SafeFileHandle safeHandle = new SafeFileHandle(readHandle, true);
            FileStream stream = null;
            StreamReader reader = null;
            try
            {
                stream = new FileStream(safeHandle, FileAccess.Read, 4096, false);
                reader = new StreamReader(stream, new UTF8Encoding(false), true);
            }
            catch
            {
                if (reader != null) reader.Dispose();
                else if (stream != null) stream.Dispose();
                else safeHandle.Dispose();
                throw;
            }
            StreamReader captured = reader;
            Thread thread = new Thread(delegate()
            {
                try
                {
                    string line;
                    while ((line = captured.ReadLine()) != null)
                    {
                        try { output(line); } catch { }
                    }
                }
                catch { }
                finally
                {
                    try { captured.Dispose(); } catch { }
                }
            });
            thread.IsBackground = true;
            thread.Name = name;
            thread.Start();
            return thread;
        }

        private static string QuoteArgument(string value)
        {
            value = value ?? "";
            if (value.Length > 0 && value.IndexOfAny(new char[] { ' ', '\t', '"' }) < 0)
                return value;
            StringBuilder builder = new StringBuilder();
            builder.Append('"');
            int backslashes = 0;
            foreach (char character in value)
            {
                if (character == '\\') backslashes++;
                else if (character == '"')
                {
                    builder.Append('\\', backslashes * 2 + 1);
                    builder.Append('"');
                    backslashes = 0;
                }
                else
                {
                    if (backslashes > 0) { builder.Append('\\', backslashes); backslashes = 0; }
                    builder.Append(character);
                }
            }
            builder.Append('\\', backslashes * 2);
            builder.Append('"');
            return builder.ToString();
        }

        private static byte[] BuildEnvironmentBlock(IEnumerable environment)
        {
            List<string> entries = new List<string>();
            foreach (DictionaryEntry entry in environment)
            {
                string key = Convert.ToString(entry.Key);
                if (string.IsNullOrEmpty(key)) continue;
                string value = entry.Value == null ? "" : Convert.ToString(entry.Value);
                entries.Add(key + "=" + value);
            }
            entries.Sort(StringComparer.OrdinalIgnoreCase);
            string block = string.Join("\0", entries.ToArray()) + "\0\0";
            return Encoding.Unicode.GetBytes(block);
        }
    }
}
