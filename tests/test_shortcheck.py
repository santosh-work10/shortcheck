import json, pathlib, shutil, subprocess, sys, tempfile, unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import shortcheck as sc

class UnitTests(unittest.TestCase):
    def test_fraction(self):
        self.assertAlmostEqual(sc.fraction("30000/1001"),29.97,places=2)
        self.assertIsNone(sc.fraction("0/0"))
        self.assertEqual(sc.fraction("1:1"),1)
    def test_number(self):
        self.assertIsNone(sc.number("nan"))
        self.assertIsNone(sc.number("-inf"))
    def test_events(self):
        self.assertEqual(sc.find_events("silence_start: 1.2\nsilence_end: 3.4\nsilence_start: 8", "silence_start","silence_end",10),
                         [{"start":1.2,"end":3.4,"duration":2.2},{"start":8,"end":10,"duration":2}])
    def test_metadata_checks(self):
        cfg=sc.parser().parse_args(["x.mp4"])
        m={"video_stream_index":0,"display_aspect_ratio":16/9,"display_width":640,
           "display_height":360,"duration_seconds":80,"average_fps":12,"audio_stream_count":0}
        self.assertEqual({x["code"] for x in sc.check(m,{},cfg)},
                         {"ASPECT","RESOLUTION","DURATION","FPS","NO_AUDIO"})

@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.root=pathlib.Path(self.temp.name)
    def tearDown(self): self.temp.cleanup()
    def fixture(self,name,video,audio=None):
        target=self.root/name
        args=["ffmpeg","-y","-v","error","-f","lavfi","-i",video]
        if audio: args+=["-f","lavfi","-i",audio,"-c:a","aac","-shortest"]
        args+=["-t","3","-c:v","libx264","-threads","1","-pix_fmt","yuv420p",str(target)]
        subprocess.run(args,check=True,timeout=60)
        return target
    def cli(self,path,*args):
        p=subprocess.run([sys.executable,str(pathlib.Path(sc.__file__)),str(path),"--json",*args],
                         capture_output=True,text=True,timeout=90)
        return p.returncode,json.loads(p.stdout)
    def test_pass(self):
        f=self.fixture("pass.mp4","testsrc2=size=720x1280:rate=30","sine=frequency=300:sample_rate=48000")
        code,d=self.cli(f,"--scan")
        self.assertEqual(code,0,d); self.assertEqual(d["status"],"pass")
        self.assertEqual(d["metadata"]["width"],720); self.assertTrue(d["analysis"]["scanned"])
    def test_fail(self):
        f=self.fixture("bad.mp4","color=black:size=320x180:rate=12")
        code,d=self.cli(f,"--scan")
        self.assertEqual(code,1,d)
        self.assertTrue({"ASPECT","RESOLUTION","FPS","NO_AUDIO","BLACK","FREEZE"}<={x["code"] for x in d["issues"]},d)
    def test_warn_strict(self):
        f=self.fixture("silent.mp4","color=black:size=720x1280:rate=30","anullsrc=r=48000:cl=mono")
        code,d=self.cli(f,"--scan")
        self.assertEqual(code,0,d); self.assertEqual(d["status"],"warn")
        self.assertIn("SILENCE",{x["code"] for x in d["issues"]})
        code,d=self.cli(f,"--scan","--strict"); self.assertEqual(code,1,d)
    def test_invalid_file(self):
        f=self.root/"invalid.mp4"; f.write_text("not a movie")
        code,d=self.cli(f); self.assertEqual(code,2); self.assertEqual(d["status"],"error")

if __name__=="__main__": unittest.main()
