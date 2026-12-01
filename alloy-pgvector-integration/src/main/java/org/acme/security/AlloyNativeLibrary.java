package org.acme.security;

import com.ironcorelabs.ironcore_alloy_java.Standalone;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;

final class AlloyNativeLibrary {
    private static final String LIBRARY_OVERRIDE = "uniffi.component.ironcore_alloy.libraryOverride";

    private AlloyNativeLibrary() {
    }

    static synchronized void configure() {
        if (System.getProperty(LIBRARY_OVERRIDE) != null) {
            return;
        }

        String os = System.getProperty("os.name");
        String arch = System.getProperty("os.arch");
        String platform = switch (os + "/" + arch) {
            case "Linux/amd64", "Linux/x86_64" -> "linux-x86-64";
            case "Linux/aarch64" -> "linux-arm";
            case "Mac OS X/x86_64" -> "darwin-x86-64";
            case "Mac OS X/aarch64" -> "darwin-aarch64";
            default -> null;
        };
        if (platform == null) {
            return; // Other platforms can supply a library on java.library.path.
        }

        String filename = System.mapLibraryName("ironcore_alloy");
        String resource = "/" + platform + "/" + filename;
        try (InputStream input = Standalone.class.getResourceAsStream(resource)) {
            if (input == null) {
                throw new IllegalStateException("Missing Alloy native library " + resource);
            }
            // The SDK loads an absolute path or a system library, so unpack its bundled binary first.
            Path library = Files.createTempFile("ironcore-alloy-", filename);
            library.toFile().deleteOnExit();
            try (OutputStream output = Files.newOutputStream(library)) {
                input.transferTo(output);
            }
            System.setProperty(LIBRARY_OVERRIDE, library.toAbsolutePath().toString());
        } catch (IOException e) {
            throw new UncheckedIOException("Could not unpack Alloy native library " + resource, e);
        }
    }
}
