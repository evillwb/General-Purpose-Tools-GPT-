using System;
using System.IO;
using System.IO.Compression;
using System.Drawing;
using System.Windows.Forms;
using System.Net;
using System.Net.NetworkInformation;
using System.Net.Sockets;
using System.Diagnostics;
using System.Reflection;
using System.Security.Cryptography;
using System.Threading;
using System.Threading.Tasks;
using System.Linq;
[assembly: AssemblyTitle("GPT // General Purpose Tools")]
[assembly: AssemblyVersion("5.2.29.0")]
class Hub:Form {
 static string home=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"GPT Hub Recovery");
 static string root;
 static string runtime {get{return Path.Combine(root,"python.exe");}}
 static string ml {get{return Path.Combine(home,"studio.path");}}
 static string url;
 static int port;
 Process child;
 bool closing;
 Label info=new Label();
 ComboBox network=new ComboBox();
 Button go=new Button(), open=new Button(), studio=new Button();
 static Color blue=Color.FromArgb(125,211,252);
 Label TextAt(string s,int y,float size,Color c){
  Label l=new Label{Text=s,ForeColor=c,Font=new Font("Segoe UI",size,FontStyle.Bold),AutoSize=true,Location=new Point(23,y)};
  Controls.Add(l);return l;
 }
 void AddButton(Button b,string s,int x,int y,int w){
  b.SetBounds(x,y,w,41);b.Text=s;b.BackColor=Color.FromArgb(32,47,76);b.ForeColor=ForeColor;b.FlatStyle=FlatStyle.Flat;b.FlatAppearance.BorderSize=0;b.Enabled=false;Controls.Add(b);
 }
 Hub(){
  Text="GPT // General Purpose Tools  5.2.29";
  Icon=Icon.ExtractAssociatedIcon(Application.ExecutablePath);
  StartPosition=FormStartPosition.CenterScreen;FormBorderStyle=FormBorderStyle.FixedSingle;MaximizeBox=false;
  Font=new Font("Segoe UI",10);BackColor=Color.FromArgb(11,16,32);ForeColor=Color.FromArgb(228,238,253);
  ClientSize=new Size(480,338);
  TextAt("GPT  //  GENERAL PURPOSE TOOLS",20,14,blue);
  info.SetBounds(26,68,430,70);info.Text="Preparing your tools…";Controls.Add(info);
  AddButton(open,"Open dashboard",26,141,235);open.BackColor=blue;open.ForeColor=BackColor;
  AddButton(studio,"Connect GPU tools",271,141,181);
  open.Click+=delegate{Process.Start(new ProcessStartInfo(url){UseShellExecute=true});};
  studio.Click+=delegate{
   using(OpenFileDialog pick=new OpenFileDialog{Title="Choose your trusted GPT Hub .venv / ml / Scripts / python.exe",Filter="ML environment|python.exe"}){
    if(pick.ShowDialog()==DialogResult.OK){
     var env=Directory.GetParent(Path.GetDirectoryName(pick.FileName));
     if(env==null || !Directory.Exists(Path.Combine(env.FullName,"Lib","site-packages","demucs"))){MessageBox.Show("Choose the Python environment with Demucs installed.");return;}
     File.WriteAllText(ml,pick.FileName);Stop();StartHub();
    }
   }
  };
  network.DropDownStyle=ComboBoxStyle.DropDownList;network.SetBounds(26,209,250,32);network.Items.Add("Laptop only");
  foreach(var nic in NetworkInterface.GetAllNetworkInterfaces().Where(n=>n.OperationalStatus==OperationalStatus.Up&&(n.NetworkInterfaceType==NetworkInterfaceType.Wireless80211||n.NetworkInterfaceType==NetworkInterfaceType.Ethernet)))
    foreach(var a in nic.GetIPProperties().UnicastAddresses){
     var v=a.Address.GetAddressBytes();
     if(v.Length==4&&(v[0]==10||v[0]==192&&v[1]==168||v[0]==172&&v[1]>=16&&v[1]<=31))network.Items.Add(a.Address.ToString());
    }
  network.SelectedIndex=0;Controls.Add(network);
  AddButton(go,"Apply network",286,203,166);
  go.Click+=delegate{
   if(network.SelectedIndex>0 && MessageBox.Show("Use only on a trusted private network. HTTP is unencrypted. Avoid sensitive files and credentials. Changing modes stops current jobs.","Phone access",MessageBoxButtons.OKCancel)!=DialogResult.OK)return;
   Stop();StartHub();
  };
  var hint=new Label{Text="For phone access choose your Wi-Fi address above.\r\nClosing this window stops the server and active jobs.",ForeColor=Color.FromArgb(163,184,212)};
  hint.SetBounds(26,265,440,56);Controls.Add(hint);
  Shown+=async delegate{try{info.Text="Preparing the local app. First launch may take a minute.";await Task.Run((Action)Install);if(!closing) StartHub();}catch(Exception ex){info.Text=ex.Message;}};
  FormClosing+=delegate{closing=true;Stop();};
 }
 static void Install(){
  Directory.CreateDirectory(home);
  root=Path.Combine(home,"app-"+Assembly.GetExecutingAssembly().ManifestModule.ModuleVersionId.ToString("N"));
  if(File.Exists(runtime))return;
  string stage=Path.Combine(home,"setup-"+Guid.NewGuid().ToString("N"));
  using(var data=Assembly.GetExecutingAssembly().GetManifestResourceStream("hub.zip"))
  using(var zip=new ZipArchive(data,ZipArchiveMode.Read))zip.ExtractToDirectory(stage);
  Directory.Move(stage,root);
 }
 static Process Launch(string arg,string ip,string pin){
  var psi=new ProcessStartInfo(runtime,"-B launch.py "+arg){WorkingDirectory=root,UseShellExecute=false,CreateNoWindow=true,RedirectStandardInput=true,RedirectStandardError=true,RedirectStandardOutput=true};
  if(arg=="--workspace" || arg=="--check-workspace"){
   psi.FileName=Path.Combine(root,"Workspace.exe");
   psi.Arguments=arg=="--check-workspace"?"--check":"";
  }
  var env=psi.EnvironmentVariables;
  env["GPT_HUB_LAUNCHER"]=Application.ExecutablePath;
  env["GPT_HUB_DATA"]=Path.Combine(home,"data");env["GPT_HUB_TMP"]=Path.Combine(home,"tmp");
  env["HUB_LAN"]=ip;env["HUB_PIN"]=pin;
  if(File.Exists(ml)){
   var p=File.ReadAllText(ml).Trim();
   if(File.Exists(p)){
    env["GPT_HUB_ML_PYTHON"]=p;
    var models=Path.GetFullPath(Path.Combine(Path.GetDirectoryName(p),@"..\..\..\data\models"));
    if(Directory.Exists(models))env["GPT_HUB_MODELS"]=models;
   }
  }
  if(!env.ContainsKey("GPT_HUB_MODELS"))env["GPT_HUB_MODELS"]=Path.Combine(home,"models");
  return Process.Start(psi);
 }
 void Stop(){
  var p=child;child=null;
  if(p!=null){if(!p.HasExited){p.StandardInput.Close();if(!p.WaitForExit(6000))p.Kill();}p.Dispose();}
 }
 async void StartHub(){
  go.Enabled=studio.Enabled=open.Enabled=network.Enabled=false;
  try{
   port=8765;
   var busy=IPGlobalProperties.GetIPGlobalProperties().GetActiveTcpListeners();
   while(busy.Any(a=>a.Port==port))port++;
   url="http://127.0.0.1:"+port+"/";
   string ip=network.SelectedIndex==0?"":network.Text;
   byte[] bytes=new byte[8];using(var rng=RandomNumberGenerator.Create())rng.GetBytes(bytes);
   string pin=(BitConverter.ToUInt64(bytes,0)%1000000000000UL).ToString("D12");
   info.Text="Starting the local server…";
   var proc=child=Launch(port.ToString(),ip,pin);proc.BeginOutputReadLine();proc.BeginErrorReadLine();
   for(int i=0;i<160;i++){
    await Task.Delay(250);if(child!=proc||closing)return;
    if(proc.HasExited)break;
    try{
     using(var wc=new WebClient()){wc.Proxy=null;var data=await wc.DownloadStringTaskAsync(new Uri(url+"api/health"));if(!data.Contains("tool_count"))continue;}
     if(child!=proc||closing)return;
     info.Text=ip==""?"Ready on this laptop\r\n"+url:"Phone address   http://"+ip+":"+port+"/\r\nPairing code   "+pin+"\r\nUse only on trusted Wi-Fi.";
     go.Enabled=open.Enabled=studio.Enabled=network.Enabled=true;
     open.PerformClick();return;
    }catch(WebException){}
   }
   throw new Exception("Could not start the local server. Check the address or retry in laptop-only mode.");
  }catch(Exception e){info.Text=e.Message;network.Enabled=go.Enabled=true;Stop();}
 }
 [STAThread]static int Main(string[] args){
  if(args.Length==2&&args[0]=="--check"){
   home=Path.GetFullPath(args[1]);Install();
   using(var p=Launch("--check","","")){
    var err=p.StandardError.ReadToEndAsync();var output=p.StandardOutput.ReadToEnd();p.WaitForExit();
    using(var desktop=Launch("--check-workspace","","")){
     var log=desktop.StandardError.ReadToEndAsync(); var test=desktop.StandardOutput.ReadToEnd();desktop.WaitForExit();
     File.WriteAllText(Path.Combine(home,"check.txt"),output+err.Result+test+log.Result);
     return p.ExitCode!=0?p.ExitCode:desktop.ExitCode;
    }
   }
  }
  bool fresh;
  using(var mutex=new Mutex(true,"Local\\GPTGeneralPurposeToolsRecovery",out fresh)){
   if(!fresh){MessageBox.Show("GPT Hub is already running. Open its window from the taskbar.");return 0;}
   Application.EnableVisualStyles();Application.SetCompatibleTextRenderingDefault(false);
   try {
    using(var splash=new Form()){
     splash.Text="GPT  //  General Purpose Tools";splash.StartPosition=FormStartPosition.CenterScreen;
     splash.FormBorderStyle=FormBorderStyle.FixedToolWindow;splash.ControlBox=false;
     splash.ClientSize=new Size(400,90);splash.BackColor=Color.FromArgb(25,28,40);
     splash.Controls.Add(new Label{Text="Preparing GPT Hub 5.2.29…",Dock=DockStyle.Fill,TextAlign=ContentAlignment.MiddleCenter,ForeColor=Color.White,Font=new Font("Segoe UI",13)});
     splash.Show();splash.Refresh();
     var install=Task.Run((Action)Install);
     while(!install.IsCompleted){Application.DoEvents();Thread.Sleep(50);}
     install.GetAwaiter().GetResult();
    }
    using(var window=Launch("--workspace","","")){
     window.BeginErrorReadLine();window.BeginOutputReadLine();window.WaitForExit();
     if(window.ExitCode==0)return 0;
     if(MessageBox.Show("The full workspace could not start. Try the fallback interface?","GPT Hub",MessageBoxButtons.YesNo)!=DialogResult.Yes)return 1;
    }
    if(Directory.Exists(Path.Combine(root,"tcl")))using(var desktop=Launch("--desktop","","")){
     desktop.BeginErrorReadLine();desktop.BeginOutputReadLine();desktop.WaitForExit();
     if(desktop.ExitCode==0)return 0;
     if(desktop.ExitCode!=20 && MessageBox.Show("Desktop startup failed. Open the local web dashboard instead?","GPT Hub",MessageBoxButtons.YesNo)!=DialogResult.Yes)return 1;
    }
   }catch(Exception e){MessageBox.Show(e.Message);return 1;}
   Application.Run(new Hub());return 0;
  }
 }
}
