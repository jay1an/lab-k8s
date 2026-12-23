import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
import uuid

src=Path(__file__).resolve().parents[3]/'services/lab-runtime/internal/training/runner.py'
loader=importlib.util.spec_from_file_location('runner',src)
runner=importlib.util.module_from_spec(loader)
loader.loader.exec_module(runner)


class RunTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        self.project=self.home/'模型 1'
        self.project.mkdir()
        self.task=str(uuid.uuid4())
        self.output=self.home/'LabRuns'/self.task
        self.spec=dict(project='模型 1',script='train.py',args=['--name','two words','*','; echo no'])
        (self.project/'train.py').write_text('import sys,json\nfrom pathlib import Path\nPath("args").write_text(json.dumps(sys.argv[1:]))\nprint("train ok")\n')
        self.addCleanup(runner.signal.signal,runner.signal.SIGTERM,runner.signal.getsignal(runner.signal.SIGTERM))

    def prepare(self):
        return runner.prepare(self.spec,self.task,self.home)

    def test_run_with_separate_snapshot(self):
        for name in ('.env','.ssh','venv','__pycache__'):
            (self.project/name).mkdir()
            (self.project/name/'ignore').write_text('ignore')
        fingerprint=self.prepare()
        (self.project/'train.py').write_text('raise SystemExit(4)')
        self.assertEqual({p.name for p in (self.output/'project').iterdir()},{'train.py'})
        self.assertEqual(runner.train(self.spec,fingerprint,str(self.output)),0)
        self.assertEqual((self.output/'console.log').read_text(),'train ok\n')
        self.assertEqual(runner.json.loads((self.output/'project/args').read_text()),self.spec['args'])
        self.assertFalse((self.project/'args').exists())

    def test_changed_copy(self):
        digest=self.prepare()
        (self.output/'project/train.py').write_text('raise SystemExit(5)')
        with self.assertRaisesRegex(runner.Reject,'project_changed'):
            runner.verify(self.spec,digest,self.output)

    def test_private(self):
        for name in ('id_rsa','credentials.json','test.pem','sample.key','link','pipe','hardlink'):
            self.task=str(uuid.uuid4())
            entry=self.project/name
            if name=='link':
                entry.symlink_to(self.home)
            elif name=='pipe':
                os.mkfifo(entry)
            elif name=='hardlink':
                os.link(self.project/'train.py',entry)
            else:
                entry.write_text('ignore')
            with self.assertRaisesRegex(runner.Reject,'unsafe_file'):
                self.prepare()
            entry.unlink()

    def test_namespace(self):
        (self.home/'LabRuns').symlink_to(self.project)
        with self.assertRaises(OSError):
            self.prepare()
        self.assertFalse((self.project/self.task).exists())

    def test_requirements(self):
        fd=os.open(self.project,runner.D_FLAGS)
        self.addCleanup(os.close,fd)
        for text in ['-e ./src','-r other.txt','--index-url https://x','https://x/archive','git+https://x','x @ file://x']:
            (self.project/'requirements.txt').write_text(text)
            with self.assertRaisesRegex(runner.Reject,'bad_requirements'):
                runner.packages(fd)
        (self.project/'requirements.txt').write_text('test-lab-58==1.2.3 # a\n')
        self.assertEqual(runner.packages(fd),['test-lab-58==1.2.3'])


if __name__=='__main__':
    unittest.main()
