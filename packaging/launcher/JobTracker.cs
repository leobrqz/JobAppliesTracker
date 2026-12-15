// JobTracker portable Windows launcher and updater coordinator.
// Compiled with the .NET Framework 4 C# compiler bundled with Windows.

using System;
using System.Collections;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Diagnostics;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;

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
        private readonly string _frontendNode;
        private readonly string _frontendServer;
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
        private Process _backendProcess;
        private Process _frontendProcess;
        private Process _windowlessProcess;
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
            _frontendNode = Path.Combine(_frontendDir, "node.exe");
            _frontendServer = Path.Combine(_frontendDir, "server.js");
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
                if (!File.Exists(_backendExe) || !File.Exists(_frontendNode) || !File.Exists(_frontendServer))
                    throw new InvalidOperationException("The application files are incomplete. Download a fresh ZIP from the releases page.");
                if (!File.Exists(Path.Combine(_frontendDir, "apps", "web", ".next", "BUILD_ID")))
                    throw new InvalidOperationException("The interface files are incomplete. Download a fresh ZIP from the releases page.");
                _version = ReadVersion(_versionFile);
                if (_version == null)
                    throw new InvalidOperationException("The application version file is invalid.");

                EnsureDefaultConfig();
                Log("Starting JobTracker " + _version + " from " + _root + " (data: " + _dataDir + ")");

                _backendPort = FindFreePort(_preferredBackendPort);
                _frontendPort = FindFreePort(_preferredFrontendPort);
                while (_frontendPort == _backendPort) _frontendPort = FindFreePort(0);

                SetStatus("Updating the local database…");
                RunDatabaseInit();

                SetStatus("Starting the local API…");
                StartBackend();
                if (!WaitForUrl("http://127.0.0.1:" + _backendPort + "/api/meta", _backendProcess, 120000))
                {
                    string detail = _backendProcess != null && _backendProcess.HasExited
                        ? "The API stopped during startup (exit " + _backendProcess.ExitCode + ")."
                        : "The API did not respond in time.";
                    throw new InvalidOperationException(detail + " See data\\logs\\backend.log.");
                }

                SetStatus("Starting the interface…");
                StartFrontend();
                if (!WaitForUrl("http://127.0.0.1:" + _frontendPort + "/dashboard", _frontendProcess, 120000))
                {
                    string detail = _frontendProcess != null && _frontendProcess.HasExited
                        ? "The interface stopped during startup (exit " + _frontendProcess.ExitCode + ")."
                        : "The interface did not respond in time.";
                    throw new InvalidOperationException(detail + " See data\\logs\\frontend.log.");
                }

                _url = "http://127.0.0.1:" + _frontendPort + "/dashboard";
                WriteRuntime();
                Log("Ready at " + _url + " (backend port " + _backendPort + ")");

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
            env["CORS_ORIGINS"] = "http://127.0.0.1:" + _frontendPort + ",http://localhost:" + _frontendPort;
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
            using (Process process = new Process())
            {
                process.StartInfo = info;
                process.OutputDataReceived += delegate(object sender, DataReceivedEventArgs e)
                {
                    if (e.Data != null) { lock (output) output.AppendLine(e.Data); }
                };
                process.ErrorDataReceived += delegate(object sender, DataReceivedEventArgs e)
                {
                    if (e.Data != null) { lock (output) output.AppendLine(e.Data); }
                };
                process.Start();
                process.BeginOutputReadLine();
                process.BeginErrorReadLine();
                bool finished = process.WaitForExit(180000);
                if (!finished)
                {
                    KillTree(process.Id);
                    throw new InvalidOperationException("Database preparation timed out. See data\\logs\\launcher.log.");
                }
                process.WaitForExit();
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

        private void StartFrontend()
        {
            ProcessStartInfo info = ChildStartInfo(_frontendNode, "\"" + _frontendServer + "\"", _frontendDir,
                new string[][]
                {
                    new string[] { "PORT", _frontendPort.ToString() },
                    new string[] { "HOSTNAME", "127.0.0.1" },
                    new string[] { "NODE_ENV", "production" },
                    new string[] { "NEXT_TELEMETRY_DISABLED", "1" },
                    new string[] { "JOBTRACKER_API_URL", "http://127.0.0.1:" + _backendPort }
                });
            _frontendProcess = StartLoggedProcess(info, "frontend.log");
        }

        private Process StartLoggedProcess(ProcessStartInfo info, string logFile)
        {
            Process process = new Process();
            process.StartInfo = info;
            process.OutputDataReceived += delegate(object sender, DataReceivedEventArgs e)
            {
                if (e.Data != null) AppendLog(logFile, e.Data);
            };
            process.ErrorDataReceived += delegate(object sender, DataReceivedEventArgs e)
            {
                if (e.Data != null) AppendLog(logFile, e.Data);
            };
            process.Start();
            process.BeginOutputReadLine();
            process.BeginErrorReadLine();
            return process;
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

        private static bool WaitForUrl(string url, Process process, int timeoutMs)
        {
            Stopwatch watch = Stopwatch.StartNew();
            while (watch.ElapsedMilliseconds < timeoutMs)
            {
                if (process != null && process.HasExited) return false;
                if (ProbeUrl(url)) return true;
                Thread.Sleep(400);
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
            if ((_backendProcess != null && _backendProcess.HasExited) ||
                (_frontendProcess != null && _frontendProcess.HasExited))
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
                KillProcessTree(_backendProcess);
                KillProcessTree(_frontendProcess);
                KillProcessTree(_windowlessProcess);
                _backendProcess = null;
                _frontendProcess = null;
                _windowlessProcess = null;
            }
        }

        private void KillProcessTree(Process process)
        {
            if (process == null) return;
            try
            {
                if (!process.HasExited)
                {
                    KillTree(process.Id);
                    process.WaitForExit(5000);
                }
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

            string[] executables = new string[]
            {
                Path.Combine(payload, "JobTracker.exe"),
                Path.Combine(payload, "app", "backend", "jat-backend.exe"),
                Path.Combine(payload, "app", "frontend", "node.exe")
            };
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
            foreach (string required in new string[]
            {
                Path.Combine(payload, "app", "frontend", "server.js"),
                Path.Combine(payload, "app", "frontend", "apps", "web", ".next", "BUILD_ID"),
                Path.Combine(payload, "app", "config.example.env")
            })
            {
                if (!File.Exists(required)) throw new InvalidOperationException("Update payload is incomplete: missing " + Path.GetFileName(required));
            }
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
}
