import pathlib, shutil, tempfile, unittest, subprocess, threading, json
from unittest.mock import patch
from engine import *
from app import parse

class Logic(unittest.TestCase):
    def test_rank(self):
        levels=[100]*100
        levels[15]=4000;levels[70]=3500
        result=rank(levels,100,20,2)
        self.assertEqual(len(result),2)
        self.assertTrue(result[0].start<=15<=result[0].end)
        self.assertTrue(result[0].end<=result[1].start or result[1].end<=result[0].start)
    def test_silence(self):self.assertEqual(rank([0]*100,100,30,8),[])
    def test_short(self):self.assertEqual(rank([1200]*5,5,30,8)[0].end,5)
    def test_captions(self):
        self.assertIn("00:01:00,000",make_srt([(59.9999,61,"Привет")]))
        self.assertNotIn("{опасно}",make_ass([(0,1,"{опасно}")],15,True))
        self.assertIn("BakugaSIL",make_ass([],15,True))
    def test_parse(self):self.assertEqual(parse("1:02:03.5"),3723.5)
    def test_cancel(self):
        event=threading.Event();event.set()
        with self.assertRaises(Cancelled):Engine(event).run(["ffmpeg","-version"])

@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg missing")
class Video(unittest.TestCase):
    def test_video(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d); src=root/"тест запись.mkv"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=size=640x360:rate=15","-f","lavfi","-i","sine=frequency=440:sample_rate=16000","-t","4","-c:v","libx264","-threads","2","-c:a","aac",str(src)],check=True)
            e=Engine(); length,a,v=e.probe(src)
            self.assertTrue(a);self.assertGreaterEqual(length,4)
            self.assertTrue(e.scan(src,length,0,15,2))
            for layout in ["fit","crop"]:
                with patch.object(e,"transcribe",return_value=[(0.1,1.6,"Привет, это тест!")]):
                    out=e.render(src,Clip(0,2),root,0,layout,"720","base",True,True)
                dur,a,v=e.probe(out)
                self.assertEqual((v["width"],v["height"]),(720,1280))
                self.assertTrue(a);self.assertAlmostEqual(dur,2,delta=.15)
                self.assertIn("Привет",out.with_suffix(".srt").read_text(encoding="utf-8-sig"))
                self.assertIn("BakugaSIL",out.with_suffix(".txt").read_text(encoding="utf-8-sig"))
            p=e.render(src,Clip(0,2),root,None,"fit","1080","small",False,True,preview=True)
            _,a,v=e.probe(p);self.assertEqual((v["width"],v["height"]),(360,640));self.assertFalse(a)
if __name__=="__main__":unittest.main()
