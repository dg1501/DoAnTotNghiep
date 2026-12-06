import http.client, json, os, re, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlencode, unquote
from html.parser import HTMLParser
from threading import BoundedSemaphore

ORIGIN='https://apps.ducduong.id.vn'
LMS='smartlearning.ducduong.id.vn'
LIMIT=512*1024
slots=BoundedSemaphore(2)
class Plain(HTMLParser):
    def __init__(self): super().__init__(convert_charrefs=True); self.parts=[]
    def handle_data(self,s): self.parts.append(s)
    def handle_starttag(self,tag,attrs):
        if tag in ('br','p','div','li','pre'): self.parts.append('\n')
def plain(s):
    p=Plain(); p.feed(s); return ''.join(p.parts).strip()
def call(port,method,path,headers,body=None,timeout=15):
    c=http.client.HTTPConnection('127.0.0.1',port,timeout=timeout)
    try:
        c.request(method,path,body=body,headers=headers)
        r=c.getresponse(); data=r.read(4*1024*1024+1)
        if len(data)>4*1024*1024: raise ValueError('oversize')
        return r.status,json.loads(data)
    finally: c.close()
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def reply(self,status,obj):
        b=json.dumps(obj,ensure_ascii=False).encode(); self.send_response(status); self.send_header('Content-Type','application/json; charset=utf-8'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_POST(self):
        if self.path!='/api/ora/analyze': return self.reply(404,{'detail':'Not found'})
        if self.headers.get('Origin')!=ORIGIN or self.headers.get('X-SmartLearning-ORA')!='1': return self.reply(403,{'detail':'Nguồn yêu cầu không hợp lệ.'})
        if not self.headers.get('Cookie') and not self.headers.get('Authorization'): return self.reply(401,{'detail':'Vui lòng đăng nhập Open edX.'})
        try:
            n=int(self.headers.get('Content-Length','0')); assert 0<n<=LIMIT
            self.connection.settimeout(15)
            d=json.loads(self.rfile.read(n)); assert isinstance(d,dict)
            loc=unquote(self.headers.get('X-ORA-Location',''))
            m=re.fullmatch(r'block-v1:([^+/?#]+\+[^+/?#]+\+[^+/?#]+)\+type@openassessment\+block@[^+/?#&]+',loc)
            assert m and d['course_id']=='course-v1:'+m.group(1)
            sid=str(uuid.UUID(d['submission_uuid'])); assert sid==d['submission_uuid'].lower()
            assert isinstance(d['question'],str) and isinstance(d['rubric'],list)
        except (ValueError,KeyError,TypeError,AssertionError,TimeoutError): return self.reply(400,{'detail':'Thiếu hoặc sai mã khóa học, ORA location hoặc UUID.'})
        if not slots.acquire(False): return self.reply(429,{'detail':'Gateway đang bận, vui lòng thử lại.'})
        try:
            h={'Host':LMS,'X-Forwarded-Proto':'https','Accept':'application/json'}
            for key in ('Cookie','Authorization'):
                if self.headers.get(key): h[key]=self.headers[key]
            path='/api/ora_staff_grader/submission?'+urlencode({'oraLocation':loc,'submissionUUID':sid})
            try: status,obj=call(8088,'GET',path,h)
            except Exception: return self.reply(502,{'detail':'Không xác minh được phiên Open edX.'})
            if status!=200: return self.reply(401 if status==401 else 403,{'detail':'Không có quyền hoặc không tìm thấy bài nộp ORA.'})
            try:
                texts=obj['response']['text']; assert isinstance(texts,list) and all(isinstance(x,str) for x in texts)
                answer='\n\n'.join(plain(x) for x in texts).strip(); assert 0<len(answer)<=40000
            except (KeyError,TypeError,AssertionError): return self.reply(422,{'detail':'Không đọc được nội dung tự luận dạng văn bản từ LMS.'})
            payload={k:d[k] for k in ('course_id','submission_uuid','question','rubric')}; payload['answer']=answer
            try: status,obj=call(18001,'POST','/api/ora/analyze',{'Content-Type':'application/json'},json.dumps(payload,ensure_ascii=False).encode(),110)
            except Exception: return self.reply(502,{'detail':'Dịch vụ phân tích ORA không phản hồi hợp lệ.'})
            if status!=200: return self.reply(502,{'detail':'Gemini ORA báo lỗi; kiểm tra dịch vụ nội bộ.'})
            return self.reply(200,obj)
        finally: slots.release()
if __name__=='__main__': ThreadingHTTPServer((os.environ['ORA_GATEWAY_BIND'],18002),Handler).serve_forever()
