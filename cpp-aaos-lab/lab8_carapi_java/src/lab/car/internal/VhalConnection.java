package lab.car.internal;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.PrintWriter;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;
import java.util.function.Consumer;

/**
 * The "Binder" of this lab: one TCP connection to the mini VHAL.
 *
 * <p>Two kinds of lines come back: replies to our requests, and EVENT lines that
 * can arrive at any moment. A background thread reads every line; events go
 * straight to the callbacks, replies go into a queue that request() waits on.
 * So, as in real Android, your callbacks run on a thread that is NOT the one
 * that subscribed.
 */
public final class VhalConnection implements AutoCloseable {
    private static final String CLOSED = "\u0000closed";

    private final Socket socket;
    private final BufferedReader in;
    private final PrintWriter out;
    private final BlockingQueue<String> replies = new LinkedBlockingQueue<>();
    private final Object requestLock = new Object();
    private volatile boolean open = true;

    private VhalConnection(Socket socket) throws IOException {
        this.socket = socket;
        this.in = new BufferedReader(new InputStreamReader(socket.getInputStream(), StandardCharsets.UTF_8));
        this.out = new PrintWriter(socket.getOutputStream(), true, StandardCharsets.UTF_8);
    }

    public static VhalConnection open(String host, int port) throws IOException {
        Socket s = new Socket(host, port);
        s.setTcpNoDelay(true);
        return new VhalConnection(s);
    }

    /** Starts the reader thread; every EVENT line (without "EVENT ") goes to {@code events}. */
    public void start(Consumer<String> events) {
        Thread reader = new Thread(() -> readLoop(events), "vhal-events");
        reader.setDaemon(true);
        reader.start();
    }

    private void readLoop(Consumer<String> events) {
        try {
            String line;
            while ((line = in.readLine()) != null) {
                if (line.startsWith("EVENT ")) {
                    events.accept(line.substring(6));
                } else {
                    replies.add(line);
                }
            }
        } catch (IOException e) {
            // socket closed: fall through
        } finally {
            open = false;
            replies.add(CLOSED);
        }
    }

    /** Sends one request and waits for its reply lines (LIST answers with many, ending in END). */
    public List<String> request(String command) {
        synchronized (requestLock) {
            if (!open) {
                throw new IllegalStateException("not connected to the VHAL");
            }
            out.println(command);
            List<String> lines = new ArrayList<>();
            while (true) {
                String r;
                try {
                    r = replies.poll(5, TimeUnit.SECONDS);
                } catch (InterruptedException e) {
                    Thread.currentThread().interrupt();
                    throw new IllegalStateException("interrupted", e);
                }
                if (r == null || CLOSED.equals(r)) {
                    throw new IllegalStateException("the VHAL did not answer: " + command);
                }
                lines.add(r);
                if (!r.startsWith("CONFIG ")) {
                    return lines;
                }
            }
        }
    }

    public boolean isOpen() {
        return open;
    }

    @Override
    public void close() {
        open = false;
        try {
            socket.close();
        } catch (IOException e) {
            // already closed
        }
    }
}
