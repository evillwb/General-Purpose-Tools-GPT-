using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

class Workspace : Form {
    const string Host="gpt-hub.invalid", Origin="https://"+Host;
    readonly string root=AppDomain.CurrentDomain.BaseDirectory;
    readonly string home=Path.GetDirectoryName(Environment.GetEnvironmentVariable("GPT_HUB_DATA"));
    readonly WebView2 view=new WebView2();
    readonly SemaphoreSlim gate=new SemaphoreSlim(1);
    readonly bool check;
    Process worker;
    int result=1;
    bool closed,hideOnClose,quitting;
    NotifyIcon hubTray;
    void OpenHub(){
        Show();
        if(WindowState==FormWindowState.Minimized)WindowState=FormWindowState.Normal;
        Activate();
    }
    void LoginSetting(string value){
        const string path=@"Software\Microsoft\Windows\CurrentVersion\Run", name="GPT Hub";
        var launcher=Environment.GetEnvironmentVariable("GPT_HUB_LAUNCHER");
        if(check||!File.Exists(launcher))return;
        var command="\""+launcher+"\"";
        try{
            using(var key=Microsoft.Win32.Registry.CurrentUser.OpenSubKey(path,false)){
                var existing=key==null?null:key.GetValue(name) as string;
                if(value=="yes" && existing!=command &&
                    MessageBox.Show(this,"Launch this copy of GPT Hub at Windows sign-in?\n"+launcher,
                    name,MessageBoxButtons.YesNo)==DialogResult.Yes){
                    using(var edit=Microsoft.Win32.Registry.CurrentUser.CreateSubKey(path))
                        edit.SetValue(name,command);
                }else if(value=="no" && existing==command){
                    using(var edit=Microsoft.Win32.Registry.CurrentUser.OpenSubKey(path,true))
                        edit.DeleteValue(name,false);
                }
            }
            using(var key=Microsoft.Win32.Registry.CurrentUser.OpenSubKey(path,false))
                view.CoreWebView2.PostWebMessageAsString(key!=null && (key.GetValue(name) as string)==command?"login-on":"login-off");
        }catch(Exception ex){MessageBox.Show(this,ex.Message);}
    }
    void TrayMode(bool enabled){
        hideOnClose=enabled;
        if(!enabled){if(hubTray!=null){hubTray.Dispose();hubTray=null;}return;}
        if(hubTray!=null)return;
        var menu=new ContextMenuStrip();
        menu.Items.Add("Open GPT Hub",null,delegate{OpenHub();});
        menu.Items.Add("Quick Drop Clipboard",null,delegate{
            try{
                string value=Clipboard.GetText();
                if(value.Trim().Length==0||value.Length>16000){MessageBox.Show("Copy up to 16,000 characters first.");return;}
                view.CoreWebView2.PostWebMessageAsJson(new JavaScriptSerializer().Serialize(new {drop=value}));
            }catch(Exception ex){MessageBox.Show(ex.Message);}
        });
        menu.Items.Add("Toggle Phone Sharing",null,delegate{OpenHub();view.CoreWebView2.PostWebMessageAsString("phone");});
        menu.Items.Add("Quit",null,delegate{quitting=true;Close();});
        hubTray=new NotifyIcon{Icon=Icon,Text="GPT Hub",ContextMenuStrip=menu,Visible=true};
        hubTray.DoubleClick+=delegate{OpenHub();};
    }
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr h,int a,ref int v,int n);

    [STAThread] static int Main(string[] args) {
        SetProcessDPIAware();
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        using(var win=new Workspace(args.Contains("--check"))){
            Application.Run(win);
            return win.result;
        }
    }
    Workspace(bool testing) {
        check=testing;
        Text="GPT  //  General Purpose Tools    5.2.30";
        Icon=Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        BackColor=Color.FromArgb(14,16,22);
        StartPosition=FormStartPosition.CenterScreen;
        ClientSize=new Size(1280,840);
        MinimumSize=new Size(800,540);
        if(check){ShowInTaskbar=false;Opacity=0;}
        else if(Screen.PrimaryScreen.WorkingArea.Height<890)WindowState=FormWindowState.Maximized;
        view.DefaultBackgroundColor=BackColor;
        view.Dock=DockStyle.Fill;
        Controls.Add(view);
        Shown+=Start;
        FormClosing+=(s,e)=>{if(!check&&!quitting&&hideOnClose&&hubTray!=null&&e.CloseReason==CloseReason.UserClosing){e.Cancel=true;Hide();}};
        FormClosed+=delegate{
            TrayMode(false);
            closed=true;
            if(worker!=null){
                try{worker.StandardInput.Close();if(!worker.WaitForExit(7500))worker.Kill();}catch{}
                worker.Dispose();
            }
        };
    }
    async void Start(object sender,EventArgs args) {
        try {
            int dark=1;DwmSetWindowAttribute(Handle,20,ref dark,4);
            var psi=new ProcessStartInfo(Path.Combine(root,"python.exe"),"-B launch.py --bridge"){
                WorkingDirectory=root,UseShellExecute=false,CreateNoWindow=true,
                RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true};
            worker=Process.Start(psi);
            if(check)worker.ErrorDataReceived+=(s,e)=>Console.Error.WriteLine(e.Data);
            worker.BeginErrorReadLine();
            var environment=await CoreWebView2Environment.CreateAsync(null,Path.Combine(home,"WorkspaceProfile"),
                new CoreWebView2EnvironmentOptions("--disable-background-networking --disable-features=msEdgeSidebarV2"));
            await view.EnsureCoreWebView2Async(environment);
            var web=view.CoreWebView2;
            web.Settings.AreHostObjectsAllowed=false;
            web.Settings.AreDevToolsEnabled=false;
            web.Settings.IsPasswordAutosaveEnabled=false;
            web.Settings.IsGeneralAutofillEnabled=false;
            web.Settings.IsStatusBarEnabled=false;
            web.AddWebResourceRequestedFilter(Origin+"/*",CoreWebView2WebResourceContext.All,CoreWebView2WebResourceRequestSourceKinds.All);
            web.WebResourceRequested+=Request;
            web.NavigationStarting+=(s,e)=>{if(e.Uri!=Origin+"/index.html")e.Cancel=true;};
            web.NewWindowRequested+=(s,e)=>{
                e.Handled=true;
                if(e.IsUserInitiated && e.Uri.StartsWith("https://docs.google.com/spreadsheets/"))
                    Process.Start(new ProcessStartInfo(e.Uri){UseShellExecute=true});
            };
            DateTime recovered=DateTime.MinValue;
            web.ProcessFailed+=(s,e)=>{
                if(closed)return;
                try{
                    File.WriteAllText(Path.Combine(home,"last-renderer-error.txt"), DateTime.UtcNow.ToString("o")+" "+e.ProcessFailedKind);
                }catch(IOException){}
                if(e.ProcessFailedKind==CoreWebView2ProcessFailedKind.RenderProcessExited &&
                    (DateTime.UtcNow-recovered).TotalSeconds>60){
                    recovered=DateTime.UtcNow;
                    BeginInvoke(new Action(()=>{if(!closed)web.Reload();}));
                }
            };
            web.WebMessageReceived+=Message;
            web.DownloadStarting+=DownloadBlob;
            web.PermissionRequested+=(s,e)=>{
                if(e.Uri.StartsWith(Origin+"/") && e.IsUserInitiated &&
                   e.PermissionKind==CoreWebView2PermissionKind.ClipboardRead)
                   e.State=CoreWebView2PermissionState.Allow;
            };
            web.Navigate(Origin+"/index.html");
            if(check){
                for(int i=0;i<110 && !closed;i++){
                    await Task.Delay(200);
                    if(await web.ExecuteScriptAsync("document.querySelectorAll('.tile').length")=="56")break;
                    if(i==109)throw new Exception("Dashboard timeout: "+await web.ExecuteScriptAsync("document.body.innerText.slice(0,180)+' '+document.querySelector('#notice')?.textContent"));
                }
                using(var png=File.Create(Path.Combine(home,"workspace.png")))
                    await web.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,png);
                await web.ExecuteScriptAsync("document.body.append(h('input',{type:'file',id:'disk-test',hidden:true}))");
                var serializer=new JavaScriptSerializer();
                var doc=serializer.DeserializeObject(await web.CallDevToolsProtocolMethodAsync("DOM.getDocument","{}")) as Dictionary<string,object>;
                var top=(Dictionary<string,object>)doc["root"];
                var node=serializer.DeserializeObject(await web.CallDevToolsProtocolMethodAsync("DOM.querySelector",serializer.Serialize(new {nodeId=top["nodeId"],selector="#disk-test"}))) as Dictionary<string,object>;
                await web.CallDevToolsProtocolMethodAsync("DOM.setFileInputFiles",serializer.Serialize(new {nodeId=node["nodeId"],files=new string[]{Path.Combine(root,"workspace","icon-192.png")}}));
                await web.ExecuteScriptAsync(File.ReadAllText(Path.Combine(root,"check-workspace.js")));
                for(int i=0;i<420;i++){
                    await Task.Delay(200);
                    var signal=await web.ExecuteScriptAsync("window.hubCheck||''");
                    if(signal=="\"OK\""){
                        Console.WriteLine("WORKSPACE OK - 56 tiles, forms, PDF, workflow, settings, shelf, offline worker and audio");
                        result=0;Close();return;
                    }
                    if(signal!="\"\"" && signal!="null")throw new Exception(signal);
                }
                throw new Exception("Workspace test timed out");
            }
            result=0;
        } catch(Exception ex) {
            result=1;
            if(check)Console.Error.WriteLine(ex.ToString());
            else if(!closed)MessageBox.Show(this,"Could not start the workspace. Check Microsoft Edge WebView2 Runtime.\n"+ex.Message,Text);
            if(!closed) Close();
        }
    }
    class Reply {
        public int status{get;set;}
        public long length{get;set;}
        public Dictionary<string,string> headers{get;set;}
        public Stream data;
    }
    static string Header(CoreWebView2HttpRequestHeaders h,string k){
        return h.Contains(k)?h.GetHeader(k):"";
    }
    Reply Exchange(string path,string method,string type,string range,Stream body,string upload="") {
        var json=new JavaScriptSerializer();
        var meta=new Dictionary<string,string>{{"path",path},{"method",method},{"content-type",type},{"range",range},{"upload",upload}};
        Stream input=worker.StandardInput.BaseStream;
        byte[] header=Encoding.UTF8.GetBytes(json.Serialize(meta)+"\n");
        input.Write(header,0,header.Length);
        byte[] b=new byte[262144];
        int n;
        while(body!=null && (n=body.Read(b,0,b.Length))>0){
            input.Write(BitConverter.GetBytes(n),0,4);
            input.Write(b,0,n);
        }
        input.Write(new byte[4],0,4);
        input.Flush();
        // Binary framing avoids base64 expansion for large PDFs and recordings.
        var reader=new BinaryReader(worker.StandardOutput.BaseStream,Encoding.UTF8,true);
        int size=reader.ReadInt32();
        if(size<1||size>65536)throw new IOException("Invalid engine response.");
        Reply answer=json.Deserialize<Reply>(Encoding.UTF8.GetString(reader.ReadBytes(size)));
        answer.data=answer.length<4194304?(Stream)new MemoryStream():
            new FileStream(Path.Combine(home,Guid.NewGuid().ToString("N")+".part"),FileMode.CreateNew,
                FileAccess.ReadWrite,FileShare.Read,65536,FileOptions.DeleteOnClose|FileOptions.SequentialScan);
        try{
            for(long left=answer.length;left>0;left-=n){
                n=reader.Read(b,0,(int)Math.Min(left,b.Length));
                if(n==0)throw new EndOfStreamException();
                answer.data.Write(b,0,n);
            }
            answer.data.Position=0;
            return answer;
        }catch{answer.data.Dispose();throw;}
    }
    async Task<Reply> Call(string path,string method,string type,string range,Stream body,string upload=""){
        await gate.WaitAsync();
        try{return await Task.Run(()=>Exchange(path,method,type,range,body,upload));}
        finally{gate.Release();}
    }
    async void Request(object sender,CoreWebView2WebResourceRequestedEventArgs e){
        var wait=e.GetDeferral();
        try{
            var req=e.Request;

            if(!req.Uri.StartsWith(Origin+"/api/")){
                var name=new Uri(req.Uri).AbsolutePath.Substring(1);
                if(!Regex.IsMatch(name,@"^[a-z0-9-]+\.(js|html|png|json|css|bin|traineddata|wasm)$"))throw new InvalidOperationException();
                var mime=name.EndsWith(".wasm")?"application/wasm":name.EndsWith(".css")?"text/css":name.EndsWith(".html")?"text/html; charset=utf-8":name.EndsWith(".png")?"image/png":name.EndsWith(".js")?"text/javascript; charset=utf-8":"application/json";
                string assetHeaders="Content-Type: "+mime+"\r\nCache-Control: no-store\r\nContent-Security-Policy: default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'";
                if(name.EndsWith("-worker.js"))assetHeaders=assetHeaders.Replace("script-src 'self' 'unsafe-inline'","script-src 'self' 'wasm-unsafe-eval'");
                if(name=="media.html")assetHeaders=assetHeaders.Replace("frame-ancestors 'none'","frame-ancestors 'self'");
                var bytes=File.ReadAllBytes(Path.Combine(root,"workspace",name));
                e.Response=view.CoreWebView2.Environment.CreateWebResourceResponse(new MemoryStream(bytes),200,"OK",assetHeaders);
                return;
            }
            var res=await Call(new Uri(req.Uri).PathAndQuery,req.Method,Header(req.Headers,"Content-Type"),Header(req.Headers,"Range"),req.Content,Header(req.Headers,"X-Hub-Upload"));

            var headers=new StringBuilder("Cache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\n");
            foreach(var h in res.headers)headers.Append(h.Key+": "+h.Value+"\r\n");
            headers.Append("Content-Length: "+res.length);
            if(!closed)e.Response=view.CoreWebView2.Environment.CreateWebResourceResponse(res.data,res.status,res.status==206?"Partial Content":res.status==200?"OK":"Response",headers.ToString());
        } catch(Exception ex) {
            if(check)Console.Error.WriteLine(ex.ToString());
            if(!closed)e.Response=view.CoreWebView2.Environment.CreateWebResourceResponse(null,502,"Engine unavailable","Cache-Control: no-store");
        } finally{wait.Complete();}
    }
    async void DownloadBlob(object sender,CoreWebView2DownloadStartingEventArgs e){
        // Device-only tools generate their results inside the renderer.
        var wait=e.GetDeferral();
        try{
            if(!e.DownloadOperation.Uri.StartsWith("blob:"+Origin+"/")){e.Cancel=true;return;}
            await Task.Yield();
            using(var dialog=new SaveFileDialog{Title="Save a copy",FileName=Path.GetFileName(e.ResultFilePath),OverwritePrompt=true}){
                if(dialog.ShowDialog(this)==DialogResult.OK)e.ResultFilePath=dialog.FileName;
                else e.Cancel=true;
            }
        }catch{e.Cancel=true;}finally{wait.Complete();}
    }
    async void Message(object sender,CoreWebView2WebMessageReceivedEventArgs e){
        if(e.Source!=Origin+"/index.html"||closed)return;
        try{
            var msg=new JavaScriptSerializer().Deserialize<Dictionary<string,string>>(e.WebMessageAsJson);
            // Leave the WebView callback before showing any native modal UI.
            await Task.Yield();
            if(msg["action"]=="tray"){TrayMode(msg["value"]=="yes");}
            else if(msg["action"]=="login"){LoginSetting(msg["value"]);}
            else if(msg["action"]=="media"){
                string message=msg["message"];
                if(message.Length>60)return;
                Text="GPT Hub 5.2.30  ·  "+message;
                if(!message.StartsWith("Progress ") && WindowState==FormWindowState.Minimized){
                    var tray=new NotifyIcon{Icon=Icon,Text="GPT Hub",Visible=true};
                    tray.ShowBalloonTip(4000,"Media transfers",message,ToolTipIcon.Info);
                    await Task.Delay(6000);
                    tray.Dispose();
                }
            }else if(msg["action"]=="folder"){
                var paths=msg["paths"].Split('\n');
                var names=msg["names"].Split('\n');
                if(paths.Length!=names.Length || paths.Length>200 || paths.Any(x=>!Regex.IsMatch(x,@"^/api/jobs/[a-f0-9]+/files/\d+$")))return;
                var last=Path.Combine(home,"last-folder.txt");
                using(var pick=new FolderBrowserDialog{Description="Save downloaded files",SelectedPath=File.Exists(last)?File.ReadAllText(last):""}){
                    if(pick.ShowDialog(this)!=DialogResult.OK)return;
                    File.WriteAllText(last,pick.SelectedPath);
                    for(int i=0;i<paths.Length;i++){
                        var name=Path.GetFileName(names[i]);
                        if(String.IsNullOrWhiteSpace(name)||name.IndexOfAny(Path.GetInvalidFileNameChars())>=0)throw new IOException("Invalid file name.");
                        var target=Path.Combine(pick.SelectedPath,name);
                        for(int n=2;File.Exists(target);n++)
                            target=Path.Combine(pick.SelectedPath,Path.GetFileNameWithoutExtension(name)+" ("+n+")"+Path.GetExtension(name));
                        var response=await Call(paths[i],"GET","","",null);
                        using(var data=response.data){
                            if(response.status!=200)throw new IOException("File unavailable. Check download history.");
                            var temp=target+"."+Guid.NewGuid().ToString("N")+".part";
                            try{
                                using(var output=new FileStream(temp,FileMode.CreateNew,FileAccess.Write))await data.CopyToAsync(output);
                                File.Move(temp,target);
                            }finally{File.Delete(temp);}
                        }
                    }
                    MessageBox.Show(this,"Saved "+paths.Length+" file(s).");
                }
            }else if(msg["action"]=="save"){
                string path=msg["path"];
                if(!Regex.IsMatch(path,@"^/api/(jobs/[a-f0-9]+/(files/\d+|zip)|shuttle/files/[\w-]+|quick-drop/[a-f0-9]{32}/file|download-history/\d+/file)$"))return;
                using(var dialog=new SaveFileDialog{Title="Save a copy",FileName=Path.GetFileName(msg["name"]),OverwritePrompt=true}){
                    if(dialog.ShowDialog(this)!=DialogResult.OK)return;
                    var response=await Call(path,"GET","","",null);
                    using(var data=response.data){
                        if(response.status!=200)throw new IOException("This result is unavailable or has expired.");
                        using(var output=new FileStream(dialog.FileName,FileMode.Create,FileAccess.Write))await data.CopyToAsync(output);
                    }
                }
            }else if(msg["action"]=="gpu"){
                using(var pick=new OpenFileDialog{Title="Choose your trusted GPT Hub ML environment",Filter="ML environment|python.exe"}){
                    if(pick.ShowDialog(this)!=DialogResult.OK)return;
                    var folder=Directory.GetParent(Path.GetDirectoryName(pick.FileName));
                    if(folder==null||!Directory.Exists(Path.Combine(folder.FullName,"Lib","site-packages","demucs")))
                        throw new IOException("Choose the Python environment with Demucs installed.");
                    if(MessageBox.Show(this,"Use this Python environment for GPU jobs after restart?\n"+pick.FileName,Text,MessageBoxButtons.YesNo)==DialogResult.Yes)
                        File.WriteAllText(Path.Combine(home,"studio.path"),pick.FileName);
                }
            }
        }catch(Exception ex){if(!closed)MessageBox.Show(this,ex.Message,Text);}
    }
}
