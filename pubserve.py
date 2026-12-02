import http.server, socketserver, os
os.chdir("/home/agent/desk/state/public")
class H(http.server.SimpleHTTPRequestHandler):
    def list_directory(self, path):
        self.send_error(404); return None
    def end_headers(self):
        self.send_header("Cache-Control","public, max-age=3600"); super().end_headers()
socketserver.ThreadingTCPServer.allow_reuse_address=True
socketserver.ThreadingTCPServer(("127.0.0.1",8091),H).serve_forever()
