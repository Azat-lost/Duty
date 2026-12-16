package dev.duty.local;

import java.io.*;
import java.nio.file.*;
import java.security.*;
import java.util.Locale;

public final class ModelFile {
    public static final String FILE = "model.litertlm";
    public static final long BYTES = 2481831936L;
    public static final String SHA256 = "3bbd6af6e175fec302cf1a0ebbbf13a0dd15a446215e20abec980042d9f27415";
    public interface Progress { void onProgress(int percent); }
    private ModelFile() { }

    public static void check(File file, Progress report) throws IOException {
        if (!file.isFile() || file.length()!=BYTES) throw new IOException("Неверный размер модели.");
        try (InputStream in = new FileInputStream(file)) {
            stream(in,null,BYTES,SHA256,report);
        }
    }

    public static void install(File dir, InputStream source, Progress report) throws IOException {
        installVerified(dir, source, BYTES, SHA256, report);
    }
    // Exposed within this package to exercise the very same code with small test vectors.
    static void installVerified(File dir, InputStream source, long size, String sha, Progress progress) throws IOException {
        File tmp = new File(dir, FILE + ".import");
        File model = new File(dir,FILE);
        if (dir.getUsableSpace() < size + 64L*1024*1024)
            throw new IOException("Недостаточно места во внутренней памяти.");
        try {
            try (FileOutputStream out=new FileOutputStream(tmp)) {
                stream(source,out,size,sha,progress);
                out.getFD().sync();
            }
            Files.move(tmp.toPath(),model.toPath(),StandardCopyOption.ATOMIC_MOVE,StandardCopyOption.REPLACE_EXISTING);
        } finally {
            Files.deleteIfExists(tmp.toPath());
        }
    }

    private static void stream(InputStream in, OutputStream out, long expect, String hash, Progress reporter) throws IOException {
        final MessageDigest md;
        try { md=MessageDigest.getInstance("SHA-256"); }
        catch (NoSuchAlgorithmException e) { throw new IOException(e); }
        byte[] block=new byte[1024*1024];
        long total=0; int n, prev=-1;
        while ((n=in.read(block))!=-1) {
            total+=n;
            if (total>expect) throw new IOException("Модель больше ожидаемого размера.");
            md.update(block,0,n);
            if (out!=null) out.write(block,0,n);
            int p=(int)(100*total/expect);
            if (p!=prev) { reporter.onProgress(p); prev=p; }
        }
        StringBuilder hex=new StringBuilder();
        for(byte b:md.digest()) hex.append(String.format(Locale.ROOT,"%02x",b&255));
        if (total!=expect || !hash.contentEquals(hex))
            throw new IOException("Файл не совпадает с проверочной суммой Gemma 4 E2B.");
    }
}
