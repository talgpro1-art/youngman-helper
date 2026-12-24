from pathlib import Path
import csv, hashlib, json, tempfile, shutil, unittest
from unittest.mock import patch
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from release_gate import use_monthly_edition
from snapshot import read_edition
from model_panels import model_panel
from streamlit.testing.v1 import AppTest
import pandas as pd

class PilotReleaseTests(unittest.TestCase):
    def test_snapshot(self):
        records=read_edition(ROOT/'data/monthly.json')['records']
        self.assertEqual(len(records),50)
        self.assertEqual(records[-1]['vehicle']['model'],'NX')
        self.assertFalse(any('버스' in x['vehicle']['vehicle'] for x in records))
        self.assertEqual(sum(bool(x['display']['options']) for x in records),42)
        for item in records:
            v=item['vehicle']; image=ROOT/v['image_file']
            self.assertEqual(hashlib.sha256(image.read_bytes()).hexdigest(),v['photo_digest'])
        sf=next(r for r in records if r['vehicle']['model']=='싼타페')
        html=model_panel(dict(sf['vehicle'],snapshot=sf),'test')
        self.assertIn('과거 견적 참고 통계',html)
        self.assertNotIn('class="yr-rate ',html)
        self.assertIn('145만 원',html)
    def test_fallback_on_new_month_or_rank(self):
        self.assertTrue(use_monthly_edition(ROOT))
        with tempfile.TemporaryDirectory() as d:
            path=Path(d);(path/'data').mkdir(); shutil.copy(ROOT/'data/monthly.json',path/'data/monthly.json')
            master=(ROOT/'vehicle_master.csv').read_text(encoding='utf-8-sig')
            (path/'vehicle_master.csv').write_text(master.replace('2026-11','2026-12'))
            self.assertFalse(use_monthly_edition(path))
    def test_entry(self):
        original=pd.read_csv
        def local(source,*args,**kwargs):
            if isinstance(source,str) and source.startswith(('http://','https://')): raise OSError('offline')
            return original(source,*args,**kwargs)
        with patch.object(pd,'read_csv',side_effect=local):
            app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=60).run()
            self.assertFalse(app.exception)
            self.assertFalse(app.error)
            cards=[m.value for m in app.markdown if '<article class="vehicle-card"' in m.value]
            self.assertEqual(len(cards),10)
            self.assertIn('주요 옵션 보기',cards[0]); self.assertIn('data:image/png;base64',cards[0]);
            app.text_input[0].set_value('렉서스 NX').run();self.assertFalse(app.exception)
            cards=[m.value for m in app.markdown if '<article class="vehicle-card"' in m.value]
            self.assertEqual(len(cards),1);self.assertIn('50위 렉서스 NX',cards[0]);
            self.assertEqual([t.label for t in app.tabs],['TOP50','가격표','옵션','업무효과'])
if __name__=='__main__':unittest.main()
