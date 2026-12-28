using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyVersion("5.1.4.0")]
[assembly: AssemblyProduct("GPT Hub Media")]
class Launcher {
    [STAThread]
    static void Main() {
        try {
            var app=Assembly.GetExecutingAssembly();
            string home=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"GPT Hub Media");
            Directory.CreateDirectory(home);
            string target=Path.Combine(home,"build-"+app.ManifestModule.ModuleVersionId);
            if(!Directory.Exists(target)){
                string staging=Path.Combine(home,Guid.NewGuid().ToString());
                using(var zip=new ZipArchive(app.GetManifestResourceStream("media.zip")))
                    zip.ExtractToDirectory(staging);
                Directory.Move(staging,target);
            }
            Process.Start(new ProcessStartInfo(Path.Combine(target,"Media.exe")){WorkingDirectory=target,UseShellExecute=false});
        } catch(Exception e){MessageBox.Show(e.Message,"Could not open GPT Hub Media");}
    }
}
