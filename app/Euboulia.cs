using System.Runtime.InteropServices;
using System.Threading.Tasks;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;
using System;
using System.IO;
using System.Drawing;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Net;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;
using System.Diagnostics;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyTitle("Euboulia")]
[assembly: AssemblyDescription("Euboulia · 1.2.0")]
[assembly: AssemblyProduct("Euboulia")]
[assembly: AssemblyVersion("1.2.0.0")]
[assembly: AssemblyFileVersion("1.2.0.0")]
[assembly: AssemblyInformationalVersion("1.2.0")]

namespace Euboulia {
    [DataContract]
    internal sealed class Reply {
        [DataMember(Name="version")] public string Version { get; set; }
        [DataMember(Name="state")] public string State { get; set; }
        [DataMember(Name="recovery")] public string Recovery { get; set; }
    }

    internal static class Ui {
        internal static bool English=true;
        internal static void Load(string home) {
            try {English=File.ReadAllText(Path.Combine(home,"language.txt")).Trim()!="zh-CN";}
            catch(IOException) {English=true;}
            catch(UnauthorizedAccessException) {English=true;}
        }
        internal static string Pick(string zh,string en){return English?en:zh;}
        internal static string Name {get{return Pick("Euboulia · 良谋","Euboulia");}}
        internal static string Title {get{return Name+" · 1.2.0";}}
    }

    internal sealed class LocalService : IDisposable {
        internal static readonly string Root = AppDomain.CurrentDomain.BaseDirectory;
        private readonly Process python = new Process();
        private readonly ManualResetEvent ready = new ManualResetEvent(false);
        private readonly object gate = new object();
        private bool started, stopped, success;
        private volatile string address;
        private volatile string reason;
        private static readonly Regex Output = new Regex(
            @"\A(?:Euboulia\s+)?(http://127\.0\.0\.1:([1-9][0-9]{2,4})/)\z",
            RegexOptions.CultureInvariant);
        internal bool Exited {get {return python.HasExited;}}
        internal string Url {get {return address;}}

        internal void Start() {
            string exe = Path.Combine(Root, @"runtime\python.exe");
            string script = Path.Combine(Root, "launch.py");
            if (!File.Exists(exe) || !File.Exists(script))
                throw new FileNotFoundException(Ui.Pick("缺少运行时或 launch.py，请修复安装，或重新解压完整目录。","Missing runtime or launch.py. Extract the entire package again."));
            python.StartInfo = new ProcessStartInfo {
                FileName=exe, Arguments="-B -X utf8 \"" + script + "\" --managed --no-browser",
                WorkingDirectory=Root, UseShellExecute=false, CreateNoWindow=true,
                RedirectStandardInput=true, RedirectStandardOutput=true, RedirectStandardError=true,
                StandardOutputEncoding=Encoding.UTF8, StandardErrorEncoding=Encoding.UTF8
            };
            python.OutputDataReceived += delegate(object sender, DataReceivedEventArgs args) {
                if (args.Data == null) { ready.Set(); return; }
                if (address != null || args.Data.Length > 160) return;
                Match m = Output.Match(args.Data.Trim());
                if (m.Success && Int32.Parse(m.Groups[2].Value) <= 65535) {
                    address=m.Groups[1].Value;
                    ready.Set();
                }
            };
            python.ErrorDataReceived += delegate(object sender, DataReceivedEventArgs args) {
                if (!String.IsNullOrWhiteSpace(args.Data))
                    reason=args.Data.Substring(0,Math.Min(args.Data.Length,300));
            };
            python.StartInfo.EnvironmentVariables["EUBOULIA_DESKTOP_UPDATES"]="1";
            started=python.Start();
            if (!started) throw new InvalidOperationException(Ui.Pick("无法启动本机服务。","Could not start the local service."));
            python.BeginErrorReadLine();
            python.BeginOutputReadLine();
            if (!ready.WaitOne(120000)) throw new TimeoutException(Ui.Pick("本机服务启动超时。","The local service timed out."));
            if (address==null) {
                if (python.WaitForExit(500)) python.WaitForExit();
                throw new InvalidOperationException(reason ?? Ui.Pick("本机服务未报告有效地址。","The local service did not report a valid address."));
            }
        }

        // Never follow a redirect or use a system proxy for local health checks.
        private Reply Read(string operation, int timeout) {
            HttpWebRequest r=(HttpWebRequest)WebRequest.Create(address+"api/"+operation);
            r.Proxy=null; r.Method="POST"; r.AllowAutoRedirect=false; r.KeepAlive=false;
            r.Timeout=timeout; r.ReadWriteTimeout=timeout;
            r.ContentType="application/json"; r.ContentLength=2;
            using(Stream s=r.GetRequestStream()) { s.WriteByte(123); s.WriteByte(125); }
            using(HttpWebResponse res=(HttpWebResponse)r.GetResponse()) {
                if (res.StatusCode!=HttpStatusCode.OK || !res.ContentType.StartsWith("application/json",StringComparison.OrdinalIgnoreCase))
                    throw new InvalidDataException(Ui.Pick("本机服务没有返回有效状态。","The local service returned an invalid status."));
                using(Stream stream=res.GetResponseStream()) {
                    var json=new DataContractJsonSerializer(typeof(Reply));
                    return (Reply)json.ReadObject(stream);
                }
            }
        }
        internal void Check(bool smoke) {
            Reply m=Read("meta",60000);
            if (m==null || String.IsNullOrEmpty(m.Version) || !m.Version.Contains("Euboulia"))
                throw new InvalidDataException(Ui.Pick("本机工作台身份校验失败。","Could not verify the local workspace."));
            if (smoke && !String.IsNullOrEmpty(m.Recovery))
                throw new InvalidDataException(Ui.Pick("牌库处于保护模式。","The library is in recovery mode."));
        }
        internal bool Reopened() {
            if (!python.WaitForExit(350)) return false;
            python.WaitForExit();
            if (python.ExitCode!=0) throw new InvalidOperationException(reason ?? Ui.Pick("本机服务意外停止。","The local service stopped unexpectedly."));
            return true;
        }
        internal bool Installing() {return Read("update-state",3000).State=="installing";}
        internal bool Busy() {
            var job=Read("job",3000);
            if(job==null || String.IsNullOrEmpty(job.State)) throw new InvalidDataException();
            return job.State=="running";
        }
        internal bool Stop() {
            lock(gate) {
                if(stopped) return success;
                stopped=true;
                if(!started) return success=true;
                try {
                    if(!python.HasExited) python.StandardInput.Close();
                } catch (IOException) { }
                  catch (InvalidOperationException) { }
                if(!python.WaitForExit(30000)) return false;
                python.WaitForExit();
                return success=python.ExitCode==0;
            }
        }
        public void Dispose() {
            Stop();
            bool complete=!started || python.HasExited;
            python.Dispose();
            if(complete) ready.Dispose();
        }
    }

    internal sealed class Desktop : Form {
        private readonly LocalService service;
        private readonly bool test;
        private readonly string home;
        private readonly WebView2 view=new WebView2();
        private readonly Label loading=new Label();
        private readonly System.Windows.Forms.Timer watch=new System.Windows.Forms.Timer();
        private readonly EventWaitHandle activate;
        private CoreWebView2Environment env;
        private bool owned,closing,ready;
        private int ticks;
        internal int Code=2;
        internal Desktop(LocalService host,string profile,EventWaitHandle signal,bool smoke) {
            service=host; home=profile; test=smoke; activate=signal;
            Text=Ui.Title; Icon=Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            BackColor=Color.FromArgb(252,251,248);
            StartPosition=FormStartPosition.CenterScreen;
            Rectangle space=Screen.FromPoint(Cursor.Position).WorkingArea;
            MinimumSize=new Size(650,480);
            Size=new Size(Math.Min(space.Width-24,Math.Max(1150,(int)(space.Width*.86))),Math.Min(space.Height-20,Math.Max(760,(int)(space.Height*.88))));
            if(test){ ShowInTaskbar=false; Opacity=0; StartPosition=FormStartPosition.Manual; Location=new Point(-24000,-24000); }
            loading.Dock=DockStyle.Fill; loading.TextAlign=ContentAlignment.MiddleCenter;
            loading.ForeColor=Color.FromArgb(186,78,41); loading.Font=new Font("Georgia",24,FontStyle.Bold);
            loading.Text=Ui.Name; Controls.Add(loading);
            view.Dock=DockStyle.Fill; view.DefaultBackgroundColor=BackColor;
            Controls.Add(view); loading.BringToFront();
            Shown+=Begin; FormClosing+=BeforeClose;
            watch.Interval=400;
            watch.Tick+=delegate {
                if(closing)return;
                if(activate!=null && activate.WaitOne(0)) { if(WindowState==FormWindowState.Minimized)WindowState=FormWindowState.Normal; Show();Activate(); }
                if(owned&&service.Exited) {Fail(Ui.Pick("本机服务已停止。请重新打开 Euboulia。","The local service stopped. Reopen Euboulia."));return;}
                if(test&&++ticks>210) Fail(Ui.Pick("桌面窗口自检超时。","Desktop self-test timed out."));
            };
        }
        private void Fail(string why) {
            if(closing||IsDisposed)return;
            closing=true;Code=2;watch.Stop();
            if(test)File.WriteAllText(Path.Combine(home,"desktop-check-error.txt"),why);
            else MessageBox.Show(this,why,Ui.Name,MessageBoxButtons.OK,MessageBoxIcon.Warning);
            Close();
        }
        private async void Begin(object sender,EventArgs args){
            try{
                watch.Start();
                await Task.Run(delegate {service.Start();service.Check(test);});
                owned=!service.Reopened();
                env=await CoreWebView2Environment.CreateAsync(null,Path.Combine(home,"WindowProfile"));
                if(closing)return;
                await view.EnsureCoreWebView2Async(env);
                var core=view.CoreWebView2;
                Configure(core);
                core.Profile.PreferredColorScheme=CoreWebView2PreferredColorScheme.Light;
                core.NavigationStarting+=delegate(object s,CoreWebView2NavigationStartingEventArgs e){
                    if(!e.Uri.StartsWith(service.Url,StringComparison.Ordinal)) e.Cancel=true;
                };
                core.WebMessageReceived+=delegate(object s,CoreWebView2WebMessageReceivedEventArgs e){
                    if(test||closing||!owned||!e.Source.StartsWith(service.Url,StringComparison.Ordinal))return;
                    try{
                        if(e.WebMessageAsJson=="\"euboulia:update\"" && service.Installing())
                            BeginInvoke(new Action(Close));
                    }catch(Exception){}
                };
                core.DownloadStarting+=Save;
                core.NavigationCompleted+=Loaded;
                core.ProcessFailed+=delegate(object s,CoreWebView2ProcessFailedEventArgs e){
                    if(e.ProcessFailedKind==CoreWebView2ProcessFailedKind.BrowserProcessExited || e.ProcessFailedKind==CoreWebView2ProcessFailedKind.RenderProcessExited)
                        Fail(Ui.Pick("界面进程已退出，请重新打开 Euboulia。","The interface closed. Reopen Euboulia."));
                };
                core.Navigate(service.Url);
            }catch(WebView2RuntimeNotFoundException){Fail(Ui.Pick("缺少 Microsoft Edge WebView2 运行时。请安装该运行时后重试。","Install the Microsoft Edge WebView2 Runtime and try again."));}
             catch(Exception ex){Fail(ex.ToString());}
        }
        private static void Configure(CoreWebView2 core){
            var settings=core.Settings;
            settings.IsStatusBarEnabled=false; settings.AreDevToolsEnabled=false;
            settings.IsPasswordAutosaveEnabled=false; settings.IsGeneralAutofillEnabled=false;
            settings.IsSwipeNavigationEnabled=false;
            core.NewWindowRequested+=delegate(object s,CoreWebView2NewWindowRequestedEventArgs e){e.Handled=true;};
        }
        private async void Loaded(object sender,CoreWebView2NavigationCompletedEventArgs e){
            if(closing)return;
            if(!e.IsSuccess){Fail(Ui.Pick("无法打开本机工作区。","Could not open the workspace. ")+e.WebErrorStatus);return;}
            try{
                Ui.Load(home); Text=Ui.Title;
                loading.Hide(); view.Focus(); ready=true; Code=0;
                if(!test)return;
                for(int i=0;i<180 && !closing;i++){

                    var ok=await view.ExecuteScriptAsync("!!document.querySelector('#mode-home [data-mode=cash]:enabled,#mode-home [data-mode=mtt]:enabled,#content .mt-report,#content .headline,#content [data-act=library],#content .stats-page-card,#content .la-step,#content .sheet')");
                    if(ok=="true"){
                        File.WriteAllText(Path.Combine(home,"desktop-check.txt"),"Euboulia desktop OK");
                        Close();return;
                    }
                    await Task.Delay(250);
                }
                if(!closing) Fail(Ui.Pick("工作区未完成加载。","The workspace did not finish loading."));
            }catch(Exception ex){Fail(ex.ToString());}
        }
        private void Save(object sender,CoreWebView2DownloadStartingEventArgs e){
            var token=e.GetDeferral();
            e.Handled=true;
            BeginInvoke(new Action(delegate{
                try{
                    using(var d=new SaveFileDialog{Title=Ui.Pick("保存导出文件","Save exported file"),FileName=Path.GetFileName(e.ResultFilePath),OverwritePrompt=true}){
                        if(d.ShowDialog(this)==DialogResult.OK)e.ResultFilePath=d.FileName;
                        else e.Cancel=true;
                    }
                }catch(Exception){e.Cancel=true;}finally{token.Complete();}
            }));
        }
        private void BeforeClose(object sender,FormClosingEventArgs e){
            if(!closing && !test && !ready && e.CloseReason==CloseReason.UserClosing){e.Cancel=true;return;}
            if(!closing && !test && owned && !service.Exited && e.CloseReason==CloseReason.UserClosing){
                bool busy=true;try{busy=service.Busy();}catch{}
                if(busy && MessageBox.Show(this,Ui.Pick("后台任务可能仍在进行。退出会中止本次任务，确定退出吗？","A task may still be running. Exiting will interrupt it. Exit now?"),Ui.Name,MessageBoxButtons.YesNo,MessageBoxIcon.Warning,MessageBoxDefaultButton.Button2)!=DialogResult.Yes){e.Cancel=true;return;}
            }
            closing=true;watch.Stop();
        }
        protected override void Dispose(bool disposing){
            if(disposing)watch.Dispose();
            base.Dispose(disposing);
        }
    }
    internal static class Program {
        [DllImport("user32.dll")] private static extern bool SetProcessDpiAwarenessContext(IntPtr context);
        [DllImport("shell32.dll",CharSet=CharSet.Unicode)] private static extern int SetCurrentProcessExplicitAppUserModelID(string id);
        [STAThread]
        private static int Main(string[] args){
            bool smoke=Array.IndexOf(args,"--smoke-test")>=0;
            string root=LocalService.Root;
            string home=Path.Combine(root,"local");
            try{
                Directory.CreateDirectory(home);
                Ui.Load(home);
                SetProcessDpiAwarenessContext(new IntPtr(-4));
                SetCurrentProcessExplicitAppUserModelID("Euboulia.Review.Desktop");
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                bool first;
                string key;
                using(var sha=System.Security.Cryptography.SHA256.Create())key=BitConverter.ToString(sha.ComputeHash(Encoding.UTF8.GetBytes(home.ToUpperInvariant()))).Replace("-","");
                using(var signal=new EventWaitHandle(false,EventResetMode.AutoReset,@"Local\Euboulia."+key,out first)){
                    if(!first){if(smoke)return 5;signal.Set();return 0;}
                    using(var host=new LocalService())
                    using(var form=new Desktop(host,home,signal,smoke)){
                        Application.Run(form);
                        return host.Stop()?form.Code:4;
                    }
                }
            }catch(Exception ex){
                if(!smoke)MessageBox.Show(Ui.Pick("Euboulia 无法启动。\n","Could not start Euboulia.\n")+ex.Message,Ui.Name);
                else File.WriteAllText(Path.Combine(home,"desktop-check-error.txt"),ex.ToString());
                return 2;
            }
        }
    }
}
