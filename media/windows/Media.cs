using System;
using System.Drawing;
using System.IO;
using System.Net;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

[assembly:System.Reflection.AssemblyVersion("5.1.4.0")]
class Media : Form {
    const string Origin="https://media.gpt-hub.invalid";
    const string Api="/api/download-history";
    CookieContainer cookies;
    string paired;
    readonly WebView2 view=new WebView2{Dock=DockStyle.Fill};
    readonly NotifyIcon tray=new NotifyIcon();
    [STAThread]
    static void Main(){
        bool first;
        using(var mutex=new Mutex(true,@"Local\GPTHubMedia",out first)){
            if(!first){MessageBox.Show("GPT Hub Media is already open.");return;}
            Application.EnableVisualStyles();
            Application.Run(new Media());
        }
    }
    Media(){
        Text="GPT Hub Media";
        Icon=Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        MinimumSize=new Size(460,540);
        Size=new Size(1050,800);
        BackColor=view.DefaultBackgroundColor=Color.FromArgb(16,18,26);
        Controls.Add(view);
        tray.Icon=Icon;tray.Text=Text;tray.Visible=true;
        tray.Click+=(s,e)=>{WindowState=FormWindowState.Normal;Activate();};
        FormClosed+=(s,e)=>tray.Dispose();
        Shown+=Start;
    }
    async void Start(object sender,EventArgs args){
        try{
            string profile=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"GPT Hub Media","Profile");
            var env=await CoreWebView2Environment.CreateAsync(null,profile);
            await view.EnsureCoreWebView2Async(env);
            var w=view.CoreWebView2;
            w.Settings.AreHostObjectsAllowed=false;
            w.Settings.AreDevToolsEnabled=false;
            w.Settings.IsStatusBarEnabled=false;
            w.Settings.IsPasswordAutosaveEnabled=false;
            w.NavigationStarting+=(s,e)=>{e.Cancel=e.Uri!=Origin+"/index.html";};
            w.NewWindowRequested+=(s,e)=>{e.Handled=true;};
            w.AddWebResourceRequestedFilter(Origin+"/*",CoreWebView2WebResourceContext.All,CoreWebView2WebResourceRequestSourceKinds.All);
            w.WebResourceRequested+=Request;
            w.DownloadStarting+=Export;
            w.WebMessageReceived+=(s,e)=>{
                if(e.Source!=Origin+"/index.html")return;
                string msg=e.TryGetWebMessageAsString();
                if(msg==null||msg.Length>55)return;
                tray.Text=msg;
                Text="GPT Hub Media · "+msg;
                if(!msg.StartsWith("Progress "))tray.ShowBalloonTip(4000,"GPT Hub Media",msg,ToolTipIcon.Info);
            };
            w.Navigate(Origin+"/index.html");
        }catch(Exception e){
            MessageBox.Show("Make sure the Microsoft Edge WebView2 runtime is installed.\n"+e.Message);
            Close();
        }
    }
    async void Export(object sender,CoreWebView2DownloadStartingEventArgs e){
        var def=e.GetDeferral();
        try{
            if(!e.DownloadOperation.Uri.StartsWith("blob:"+Origin+"/")){e.Cancel=true;return;}
            await Task.Yield();
            using(var save=new SaveFileDialog{Title="Save MP3 copy",FileName=Path.GetFileName(e.ResultFilePath),OverwritePrompt=true}){
                if(save.ShowDialog(this)==DialogResult.OK)e.ResultFilePath=save.FileName;
                else e.Cancel=true;
            }
        }catch{e.Cancel=true;}finally{def.Complete();}
    }
    async void Request(object sender,CoreWebView2WebResourceRequestedEventArgs e){
        var def=e.GetDeferral();
        try{
            var req=e.Request;
            string path=new Uri(req.Uri).AbsolutePath;
            if(req.Method!="GET")throw new InvalidDataException();
            string type=null;
            switch(path){
                case "/index.html": type="text/html";break;
                case "/media.js": type="application/javascript";break;
                case "/media.css": type="text/css";break;
                case "/icon.png": type="image/png";break;
            }
            if(type!=null){
                var data=File.ReadAllBytes(Path.Combine(Application.StartupPath,"assets",path.Substring(1)));
                e.Response=view.CoreWebView2.Environment.CreateWebResourceResponse(new MemoryStream(data),200,"OK","Content-Type: "+type+"\r\nCache-Control: no-store");
                return;
            }
            bool index=path==Api;
            if(!index&&!Regex.IsMatch(path,"^"+Api+"/[0-9]+/file$"))throw new InvalidDataException();
            string address=req.Headers.GetHeader("X-Hub-Address");
            int port;
            bool local=int.TryParse(address,out port);
            if(local){
                if(port<1024||port>65535)throw new InvalidDataException();
                address="http://127.0.0.1:"+port;
            }else{
                Uri site=new Uri(address);
                IPAddress ip;
                if(!Regex.IsMatch(address,@"^http://[0-9.]+:[0-9]{4,5}$")||site.Port<1024||
                   !IPAddress.TryParse(site.Host,out ip))throw new InvalidDataException();
                byte[] v=ip.GetAddressBytes();
                if(v.Length!=4||!(v[0]==10||v[0]==172&&v[1]>=16&&v[1]<=31||v[0]==192&&v[1]==168))
                    throw new InvalidDataException();
                if(index){
                    paired=null;
                    string pin=req.Headers.GetHeader("X-Hub-Pin");
                    if(!Regex.IsMatch(pin,"^[0-9]{12}$"))throw new InvalidDataException();
                    var pair=(HttpWebRequest)WebRequest.Create(address+"/pair");
                    pair.CookieContainer=cookies=new CookieContainer();
                    pair.AllowAutoRedirect=false;pair.Proxy=null;pair.Method="POST";
                    pair.ContentType="application/x-www-form-urlencoded";
                    byte[] body=System.Text.Encoding.ASCII.GetBytes("pin="+pin);
                    pair.ContentLength=body.Length;
                    using(var timer=new CancellationTokenSource(15000))
                    using(timer.Token.Register(pair.Abort)){
                        using(var stream=await pair.GetRequestStreamAsync())await stream.WriteAsync(body,0,body.Length);
                        using(var reply=(HttpWebResponse)await pair.GetResponseAsync()){
                            if((int)reply.StatusCode!=303||cookies.GetCookies(site)["hub_pair"]==null)throw new InvalidDataException();
                            paired=address;
                        }
                    }
                }
                if(address!=paired)throw new InvalidDataException();
            }
            var http=(HttpWebRequest)WebRequest.Create(address+path);
            if(!local)http.CookieContainer=cookies;
            http.AllowAutoRedirect=false;http.Proxy=null;
            if(!index){
                Match span=Regex.Match(req.Headers.GetHeader("Range"),@"^bytes=(\d+)-(\d+)$");
                long start=long.Parse(span.Groups[1].Value),end=long.Parse(span.Groups[2].Value);
                if(end<start||end-start>=2097152)throw new InvalidDataException();
                http.AddRange(start,end);
            }
            using(var timeout=new CancellationTokenSource(30000))
            using(timeout.Token.Register(http.Abort))
            using(var res=(HttpWebResponse)await http.GetResponseAsync()){
                int status=(int)res.StatusCode;
                if(status!=(index?200:206))throw new InvalidDataException();
                string headers="Cache-Control: no-store\r\nContent-Type: "+(index?"application/json":"application/octet-stream")+"\r\n";
                if(!index)headers+="Content-Range: "+res.Headers["Content-Range"]+"\r\n";
                var bytes=new MemoryStream();
                var buf=new byte[65536];
                using(var stream=res.GetResponseStream()){
                    int n;
                    while((n=await stream.ReadAsync(buf,0,buf.Length))>0){
                        if(bytes.Length+n>(index?16777216:2097152))throw new InvalidDataException();
                        bytes.Write(buf,0,n);
                    }
                }
                bytes.Position=0;
                if(!IsDisposed)e.Response=view.CoreWebView2.Environment.CreateWebResourceResponse(bytes,status,index?"OK":"Partial Content",headers);
            }
        }catch{
            if(!IsDisposed)e.Response=view.CoreWebView2.Environment.CreateWebResourceResponse(null,502,"Hub unavailable","Cache-Control: no-store");
        }finally{def.Complete();}
    }
}
