import copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock
from studio.local_llm import identity,plan,generate,save

class LocalLLMTests(unittest.TestCase):
    def setUp(self):
        self.model="fixture:1"
        self.digest="a"*64
        self.provider=Mock()
        self.draft={"version":1,"title":"Garden","language":"English",
            "characters":[{"id":"maya","name":"Maya","appearance":"Adult gardener","voice":"Calm"}],
            "shots":[{"number":1,"duration":5,"characters":["maya"],"location":"Garden","visual":"Maya waters flowers","camera":"Wide shot","lighting":"Daylight","emotion":"Peaceful","dialogue":[]}]}
        self.response={"model":self.model,"done":True,"done_reason":"stop","eval_count":90,
                       "message":{"role":"assistant","content":json.dumps(self.draft)}}
        self.provider.request.side_effect=self.request
    def request(self,path,payload=None):
        if path=="/api/tags":return {"models":[{"name":self.model,"digest":self.digest}]}
        if path=="/api/version":return {"version":"fixture"}
        if path=="/api/chat":return self.response
        raise AssertionError(path)
    def test_schema_valid_draft(self):
        p=plan(self.provider,self.model,"Original garden scene")
        r=generate(self.provider,p,p["sha256"])
        self.assertEqual(r["draft"]["title"],"Garden")
        self.assertEqual(r["receipt"]["generated_tokens"],90)
        chat=next(c.args[1] for c in self.provider.request.call_args_list if c.args[0]=="/api/chat")
        self.assertEqual(chat["options"]["num_gpu"],0)
        self.assertIsInstance(chat["format"],dict)
        self.assertNotIn("tools",chat)
    def test_wrong_approval_no_inference(self):
        p=plan(self.provider,self.model,"Garden")
        with self.assertRaisesRegex(ValueError,"digest mismatch"):generate(self.provider,p,"0"*64)
        self.assertFalse(any(c.args[0]=="/api/chat" for c in self.provider.request.call_args_list))
    def test_model_changed_no_inference(self):
        p=plan(self.provider,self.model,"Garden");self.digest="b"*64
        with self.assertRaisesRegex(ValueError,"changed"):generate(self.provider,p,p["sha256"])
        self.assertFalse(any(c.args[0]=="/api/chat" for c in self.provider.request.call_args_list))
    def test_unknown_model_no_pull(self):
        with self.assertRaisesRegex(ValueError,"installed"):identity(self.provider,"other:1")
        self.assertFalse(any(c.args[0]=="/api/pull" for c in self.provider.request.call_args_list))
    def test_invalid_cast_rejected(self):
        p=plan(self.provider,self.model,"Garden")
        self.draft["shots"][0]["characters"]=["unknown"]
        self.response["message"]["content"]=json.dumps(self.draft)
        with self.assertRaises(ValueError):generate(self.provider,p,p["sha256"])
    def test_truncated_response_rejected(self):
        p=plan(self.provider,self.model,"Garden");self.response["done_reason"]="length"
        with self.assertRaisesRegex(ValueError,"incomplete"):generate(self.provider,p,p["sha256"])
    def test_changed_during_inference(self):
        p=plan(self.provider,self.model,"Garden")
        def changed(path,payload=None):
            if path=="/api/chat":self.digest="b"*64
            return self.request(path,payload)
        self.provider.request.side_effect=changed
        with self.assertRaisesRegex(ValueError,"during inference"):generate(self.provider,p,p["sha256"])
    def test_exclusive_output(self):
        p=plan(self.provider,self.model,"Garden");r=generate(self.provider,p,p["sha256"])
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"draft.json";save(r,f)
            self.assertEqual(json.loads(f.read_text())["draft"],r["draft"])
            with self.assertRaises((ValueError,FileExistsError)):save(r,f)
if __name__=="__main__":unittest.main()
