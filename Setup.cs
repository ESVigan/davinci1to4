using System;
using System.IO;
using System.Reflection;
using System.Diagnostics;
using System.Windows.Forms;
using System.Security.Principal;
using System.Collections.Generic;
using System.Linq;
[assembly: AssemblyVersion("1.2.6.0")]
[assembly: AssemblyProduct("davinci1to4")]
class Setup {
    const string title = "达芬奇片段上色 v1.2.6";
    static readonly string[] files = {"check.png", "export_batch.py", "subtitle_worker.py", "update.ps1", "达芬奇片段上色.py"};
    static void Install(string root) {
        string support = Path.Combine(root, "ResolveColorToolSupport");
        Directory.CreateDirectory(support);
        var prior = new Dictionary<string,byte[]>();
        try {
            foreach(string name in files) {
                string dest = Path.Combine(name==files.Last()?root:support,name);
                using(var src=Assembly.GetExecutingAssembly().GetManifestResourceStream(name))
                using(var mem=new MemoryStream()) {
                    src.CopyTo(mem); byte[] data=mem.ToArray();
                    if(data.Length==0) throw new IOException(name);
                    prior[dest]=File.Exists(dest)?File.ReadAllBytes(dest):null;
                    File.WriteAllBytes(dest,data);
                    if(!File.ReadAllBytes(dest).SequenceEqual(data)) throw new IOException(name);
                }
            }
        } catch(Exception ex) {
            var errors=new List<string>();
            foreach(var item in prior) try {
                if(item.Value==null) File.Delete(item.Key); else File.WriteAllBytes(item.Key,item.Value);
            } catch {errors.Add(item.Key);}
            throw new IOException(ex.Message+(errors.Count==0?"":"\n无法还原："+String.Join("、",errors)));
        }
    }
    [STAThread] static int Main(string[] args) {
        bool test=args.Length==1 && args[0]=="/selftest";
        try {
            if(test) {
                string tmp=Path.Combine(Path.GetTempPath(),"davinci1to4-"+Guid.NewGuid().ToString("N"));
                Install(tmp); File.WriteAllText(Path.Combine(tmp,files.Last()),"old"); Install(tmp);
                return 0;
            }
            if(Process.GetProcessesByName("Resolve").Length>0) throw new Exception("请保存工程并完全退出达芬奇，再双击安装程序。");
            if(!new WindowsPrincipal(WindowsIdentity.GetCurrent()).IsInRole(WindowsBuiltInRole.Administrator)) {
                var start=new ProcessStartInfo(Application.ExecutablePath){Verb="runas",UseShellExecute=true};
                using(var child=Process.Start(start)){child.WaitForExit();return child.ExitCode;}
            }
            Install(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData),@"Blackmagic Design\DaVinci Resolve\Support\Workflow Integration Plugins"));
            MessageBox.Show("安装完成。\n\n打开达芬奇 → 工作区 → 流程整合 → 达芬奇片段上色",title,MessageBoxButtons.OK,MessageBoxIcon.Information);
            return 0;
        } catch(Exception ex) {
            if(!test) MessageBox.Show(ex.Message,title+" · 未完成安装",MessageBoxButtons.OK,MessageBoxIcon.Warning);
            return 1;
        }
    }
}
