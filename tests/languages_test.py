"""Language preference, fallback and preservation of user-provided record fields."""
from pathlib import Path
import sys,tempfile,unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import locations,messages


class Languages(unittest.TestCase):
    def test_selection(self):
        with tempfile.TemporaryDirectory() as folder:
            home=Path(folder)
            self.assertEqual(locations.language(home),'en')
            self.assertEqual(set(locations.LANGUAGES),
                             {'en','zh-CN','zh-TW','fr','de','es','ru','pt-BR','ja','it'})
            for locale in locations.LANGUAGES:
                self.assertEqual(locations.save_language(home,locale),{'language':locale})
                self.assertEqual(locations.language(home),locale)
            for invalid in (None,'','../xx','ja-JP','en" data-a="xyz',[],{}):
                with self.assertRaises(ValueError):locations.save_language(home,invalid)
                self.assertEqual(locations.language(home),locations.LANGUAGES[-1])
            (home/'language.txt').write_text('invalid','ascii')
            self.assertEqual(locations.language(home),'en')

    def test_appearance(self):
        with tempfile.TemporaryDirectory() as folder:
            home=Path(folder)
            self.assertEqual(locations.theme(home),'sand')
            self.assertEqual(locations.THEMES,('sand','forest','rose','midnight','graphite','carbon'))
            for value in locations.THEMES:
                self.assertEqual(locations.save_theme(home,value),{'theme':value})
                self.assertEqual(locations.theme(home),value)
            for value in (None,[],{},'','light','../x','sand" onclick="x'):
                with self.assertRaises(ValueError):locations.save_theme(home,value)
                self.assertEqual(locations.theme(home),'carbon')
            (home/'theme.txt').write_bytes(b'\xff')
            self.assertEqual(locations.theme(home),'sand')

    def test_only_status_fields(self):
        value='统计已就绪。'
        job={'message':value,'filename':value,'raw':value}
        library={'name':value,'source':value,'sources':[value],'job':job,
                 'players':[{'name':value,'id':value}],'notes':[value]}
        for locale in locations.LANGUAGES:
            translated=messages.translate_response('meta',library,locale)
            self.assertEqual(translated,{**library,'job':{**job,'message':messages.message(value,locale)}})
            self.assertEqual(messages.translate_response('hand',job,locale),job)
        self.assertEqual(job['message'],value)
        self.assertEqual(messages.message(value,'zh-CN'),value)
        self.assertEqual(messages.message(value,'en'),'Stats ready. ')

    def test_bundled_catalog(self):
        tables=messages._catalog()
        self.assertEqual(set(tables),set(locations.LANGUAGES)-{'en','zh-CN'})
        for locale,table in tables.items():
            with self.subTest(locale=locale):
                self.assertEqual(table.keys(),tables['fr'].keys())
                for k in ('New GG MTT library','Tournament overview','Getting started','Choose a game mode'):
                    self.assertTrue(table[k].strip())
                    self.assertNotEqual(table[k],k)
                for v in table.values():
                    self.assertTrue(v.strip())
                    self.assertNotRegex(v,'[<"▁�]')

    def test_catalog_is_applied_once(self):
        value='统计已就绪。'
        with patch.object(messages,'_catalog',return_value={'fr':{'Stats ready. ':'Chargé. ','Chargé. ':'twice'}}):
            messages._strings.cache_clear()
            try:
                self.assertEqual(messages.message(value+'7','fr'),'Chargé. 7')
                self.assertEqual(messages.message('手牌','fr'),'Hands')
                self.assertEqual(messages.message('手牌','zh-TW'),'手牌')
            finally:messages._strings.cache_clear()


if __name__=='__main__':unittest.main()
