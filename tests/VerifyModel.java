import java.nio.file.*;
import java.util.*;
import java.net.*;
import javax.tools.*;
public class VerifyModel {
    public static void main(String[] args) throws Exception {
        JavaCompiler compiler=ToolProvider.getSystemJavaCompiler();
        if (compiler==null) throw new IllegalStateException("Full JDK 17 or 21 needed");
        Path tmp=Files.createTempDirectory("duty-test");
        try {
            int result=compiler.run(null,null,null,"-source","17","-target","17","-proc:none","-encoding","UTF-8","-d",tmp.toString(),
                "android/app/src/main/java/dev/duty/local/ModelFile.java","tests/ModelTrial.java");
            if (result!=0) throw new IllegalStateException("Compilation failed");
            try(URLClassLoader loader=new URLClassLoader(new URL[]{tmp.toUri().toURL()})){
                loader.loadClass("dev.duty.local.ModelTrial").getMethod("run",Path.class).invoke(null,tmp);
            }
        } finally {
            List<Path> list;
            try(var walk=Files.walk(tmp)){list=walk.sorted(Comparator.reverseOrder()).toList();}
            for (Path p:list)Files.deleteIfExists(p);
        }
    }
}
