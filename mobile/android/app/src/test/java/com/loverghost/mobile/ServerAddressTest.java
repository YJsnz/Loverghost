package com.loverghost.mobile;

import org.junit.Test;
import java.net.URI;
import static org.junit.Assert.*;

public final class ServerAddressTest {
    @Test public void acceptsPrivateLanHttpAndNormalizesRoot() {
        assertEquals("http://192.168.1.24:8000/", ServerAddress.parse("http://192.168.1.24:8000").toString());
        assertEquals("http://10.0.2.2:8000/", ServerAddress.parse("http://10.0.2.2:8000/").toString());
    }
    @Test public void rejectsPublicHttpAndNonRootAddresses() {
        assertThrows(IllegalArgumentException.class, () -> ServerAddress.parse("http://8.8.8.8:8000"));
        assertThrows(IllegalArgumentException.class, () -> ServerAddress.parse("http://192.168.1.24:8000/admin"));
        assertThrows(IllegalArgumentException.class, () -> ServerAddress.parse("http://user@192.168.1.24:8000"));
        assertThrows(IllegalArgumentException.class, () -> ServerAddress.parse("http://192.168.1.24:65536"));
        assertThrows(IllegalArgumentException.class, () -> ServerAddress.parse("http://192.168.1.24:0"));
        assertThrows(IllegalArgumentException.class, () -> ServerAddress.parse("https://example.org/?next=private"));
    }
    @Test public void acceptsPublicHttpsAndComparesOrigins() {
        URI base = ServerAddress.parse("https://example.org");
        assertTrue(ServerAddress.sameOrigin(base, URI.create("https://example.org/v1/admin/overview")));
        assertFalse(ServerAddress.sameOrigin(base, URI.create("https://evil.example/v1/admin/overview")));
        assertFalse(ServerAddress.sameOrigin(base, URI.create("https://example.org:444/v1/admin/overview")));
    }
}
