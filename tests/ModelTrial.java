package dev.duty.local;
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.security.*;
public class ModelTrial {
    public static void run(Path dir) throws Exception {
        byte[] real=new byte[2*1024*1024+13];
        new Random(2345).nextBytes(real);
        String sha=HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(real));
        List<Integer> progress=new ArrayList<>();
        ModelFile.installVerified(dir.toFile(),new ByteArrayInputStream(real),real.length,sha,progress::add);
        if(progress.get(progress.size()-1)!=100)throw new Exception("progress");
        Path saved=dir.resolve(ModelFile.FILE);
        byte[] corrupt=real.clone();
        corrupt[999]^=1;
        for(byte[] wrong:List.of(corrupt,Arrays.copyOf(real,real.length-1),Arrays.copyOf(real,real.length+1))){
            try {
                ModelFile.installVerified(dir.toFile(),new ByteArrayInputStream(wrong),real.length,sha,progress::add);
                throw new Exception("bad bytes accepted");
            }catch(IOException expected){ }
            if(!Arrays.equals(real,Files.readAllBytes(saved))||Files.exists(dir.resolve(ModelFile.FILE+".import")))
                throw new Exception("Old file was changed or partial file was left");
        }
        try {ModelFile.check(saved.toFile(),progress::add);throw new Exception("dummy accepted as model");}
        catch (IOException expected){ }
        System.out.println("PASS real Java importer using synthetic bytes, 3 bad replacements refused, production size gate refused dummy");
    }
}
