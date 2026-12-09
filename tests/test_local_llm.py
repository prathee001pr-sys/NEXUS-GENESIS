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
    def linked(self,count=3):
        shot=self.draft["shots"][0]
        self.draft["shots"]=[{**copy.deepcopy(shot),"number":i,"visual":f"Garden action {i}"} for i in range(1,count+1)]
        self.response["message"]["content"]=json.dumps(self.draft)
        return plan(self.provider,self.model,"A linked garden story",shot_count=count)
    def test_linked_shots_and_schema(self):
        p=self.linked();r=generate(self.provider,p,p["sha256"])
        self.assertEqual(len(r["draft"]["shots"]),3)
        self.assertEqual(sum(x["duration"] for x in r["draft"]["shots"]),15)
        self.assertEqual(p["body"]["shot_count"],3)
        chat=next(c.args[1] for c in self.provider.request.call_args_list if c.args[0]=="/api/chat")
        self.assertEqual(chat["format"]["properties"]["shots"]["minItems"],3)
        self.assertEqual(chat["format"]["properties"]["shots"]["maxItems"],3)
    def test_invalid_shot_count_no_call(self):
        for count in (0,7,True,2.0):
            with self.assertRaises(ValueError):plan(self.provider,self.model,"Garden",shot_count=count)
        self.provider.request.assert_not_called()
    def test_repeated_visual_rejected(self):
        p=self.linked();self.draft["shots"][1]["visual"]=self.draft["shots"][0]["visual"]
        self.response["message"]["content"]=json.dumps(self.draft)
        with self.assertRaisesRegex(ValueError,"repeated visual"):generate(self.provider,p,p["sha256"])
    def test_missing_linked_cast_rejected(self):
        p=self.linked();self.draft["shots"][1]["characters"]=[]
        self.response["message"]["content"]=json.dumps(self.draft)
        with self.assertRaisesRegex(ValueError,"linked-shot"):generate(self.provider,p,p["sha256"])
    def test_wrong_linked_duration_or_count(self):
        p=self.linked();self.draft["shots"][1]["duration"]=4
        self.response["message"]["content"]=json.dumps(self.draft)
        with self.assertRaises(ValueError):generate(self.provider,p,p["sha256"])
        self.draft["shots"].pop();self.response["message"]["content"]=json.dumps(self.draft)
        with self.assertRaisesRegex(ValueError,"reviewed scope"):generate(self.provider,p,p["sha256"])
    def test_changed_scope_requires_new_approval(self):
        p=self.linked();p["body"]["shot_count"]=4
        with self.assertRaisesRegex(ValueError,"digest mismatch"):generate(self.provider,p,p["sha256"])
        self.assertFalse(any(c.args[0]=="/api/chat" for c in self.provider.request.call_args_list))
    def test_tool_request_rejected(self):
        p=self.linked();self.response["message"]["tool_calls"]=[{"function":{"name":"shell"}}]
        with self.assertRaisesRegex(ValueError,"assistant response"):generate(self.provider,p,p["sha256"])
    def two_characters(self):
        self.linked()
        self.draft["characters"].append({"id":"ravi","name":"Ravi","appearance":"Adult in a green coat","voice":"Gentle"})
        self.draft["shots"][1]["characters"]=["ravi"]
        self.draft["shots"][2]["characters"]=["maya","ravi"]
        self.response["message"]["content"]=json.dumps(self.draft)
        return plan(self.provider,self.model,"Two gardeners cooperate",shot_count=3,character_count=2)
    def test_two_character_linked_story(self):
        p=self.two_characters();r=generate(self.provider,p,p["sha256"])
        self.assertEqual(len(r["draft"]["characters"]),2)
        self.assertEqual(r["draft"]["shots"][2]["characters"],["maya","ravi"])
        self.assertEqual(p["body"]["character_count"],2)
    def test_unused_character_rejected(self):
        p=self.two_characters()
        for shot in self.draft["shots"]:shot["characters"]=["maya"]
        self.response["message"]["content"]=json.dumps(self.draft)
        with self.assertRaisesRegex(ValueError,"every reviewed character"):generate(self.provider,p,p["sha256"])
    def test_duplicate_names_rejected(self):
        p=self.two_characters();self.draft["characters"][1]["name"]="MAYA"
        self.response["message"]["content"]=json.dumps(self.draft)
        with self.assertRaisesRegex(ValueError,"distinct character names"):generate(self.provider,p,p["sha256"])
    def test_two_character_narrator_rejected(self):
        p=self.two_characters();self.draft["shots"][0]["dialogue"]=[{"speaker":"narrator","text":"Hello","start":0,"end":1}]
        self.response["message"]["content"]=json.dumps(self.draft)
        with self.assertRaisesRegex(ValueError,"speaker must be present"):generate(self.provider,p,p["sha256"])
    def test_six_shot_scope(self):
        p=self.linked(6);r=generate(self.provider,p,p["sha256"])
        self.assertEqual(sum(x["duration"] for x in r["draft"]["shots"]),30)
    def test_invalid_character_count(self):
        for n in (0,3,True,2.0):
            with self.assertRaises(ValueError):plan(self.provider,self.model,"Garden",character_count=n)
        self.provider.request.assert_not_called()
if __name__=="__main__":unittest.main()
