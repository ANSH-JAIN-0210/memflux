import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from memflux.backend import Llama

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def do_POST(self):
        body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.messages.append((self.path,body))
        self.send_response(200)
        self.end_headers()
        if self.path=="/completion":
            self.wfile.write(b'data: {"content":"hello","stop":false}\n\ndata: {"content":"","stop":true}\n\n')
        else:
            self.wfile.write(b'{"success":true}')
class Adapter(unittest.TestCase):
    def test_protocol_contract(self):
        server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
        server.messages=[]
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            backend=Llama(f"http://127.0.0.1:{server.server_port}")
            backend.save(1,"test.kv")
            backend.erase(1)
            backend.restore(1,"test.kv")
            self.assertEqual(backend.complete(1,"prompt").text,"hello")
            self.assertEqual(server.messages[0],("/slots/1?action=save",{"filename":"test.kv"}))
            self.assertEqual(server.messages[-1][1]["id_slot"],1)
            self.assertTrue(server.messages[-1][1]["cache_prompt"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
if __name__=="__main__": unittest.main()
