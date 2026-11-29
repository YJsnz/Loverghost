package com.loverghost.mobile;

import java.net.URI;
import java.net.URISyntaxException;
import java.util.Locale;

final class ServerAddress {
    private ServerAddress() {}

    static URI parse(String raw) throws IllegalArgumentException {
        if (raw == null || raw.trim().isEmpty()) throw new IllegalArgumentException("请输入电脑上的服务地址。");
        final URI uri;
        try {
            uri = new URI(raw.trim());
        } catch (URISyntaxException exception) {
            throw new IllegalArgumentException("地址格式无效。请填写 http://192.168.x.x:8000 这样的地址。");
        }
        String scheme = uri.getScheme() == null ? "" : uri.getScheme().toLowerCase(Locale.ROOT);
        String host = uri.getHost();
        if ((!scheme.equals("http") && !scheme.equals("https"))
                || host == null || uri.getUserInfo() != null || uri.getQuery() != null || uri.getFragment() != null
                || uri.getPort() == 0 || uri.getPort() > 65535
                || (uri.getRawPath() != null && !uri.getRawPath().isEmpty() && !uri.getRawPath().equals("/"))) {
            throw new IllegalArgumentException("只接受 http/https 服务根地址，不接受路径、账号或参数。");
        }
        if (scheme.equals("http") && !isPrivateLanHost(host)) {
            throw new IllegalArgumentException("明文 HTTP 仅允许本机或私有局域网地址；公网地址请使用 HTTPS。");
        }
        try {
            return new URI(scheme, null, host, uri.getPort(), "/", null, null);
        } catch (URISyntaxException exception) {
            throw new IllegalArgumentException("服务地址无效。");
        }
    }

    static boolean sameOrigin(URI base, URI target) {
        if (base == null || target == null || base.getHost() == null || target.getHost() == null) return false;
        return base.getScheme().equalsIgnoreCase(target.getScheme())
                && base.getHost().equalsIgnoreCase(target.getHost())
                && effectivePort(base) == effectivePort(target);
    }

    static boolean isPrivateLanHost(String host) {
        String normalized = host.toLowerCase(Locale.ROOT);
        if (normalized.equals("localhost") || normalized.equals("10.0.2.2")) return true;
        if (normalized.endsWith(".local")) return true;
        String[] parts = normalized.split("\\.", -1);
        if (parts.length != 4) return false;
        int[] octets = new int[4];
        try {
            for (int i = 0; i < 4; i++) {
                if (parts[i].isEmpty() || (parts[i].length() > 1 && parts[i].startsWith("0"))) return false;
                octets[i] = Integer.parseInt(parts[i]);
                if (octets[i] < 0 || octets[i] > 255) return false;
            }
        } catch (NumberFormatException exception) {
            return false;
        }
        return octets[0] == 10
                || (octets[0] == 172 && octets[1] >= 16 && octets[1] <= 31)
                || (octets[0] == 192 && octets[1] == 168)
                || (octets[0] == 169 && octets[1] == 254)
                || octets[0] == 127;
    }

    private static int effectivePort(URI uri) {
        if (uri.getPort() >= 0) return uri.getPort();
        return uri.getScheme().equalsIgnoreCase("https") ? 443 : 80;
    }
}
