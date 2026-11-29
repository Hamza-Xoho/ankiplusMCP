"""Sibling-cloze leakage and list-cloze warnings in check_cards (post-mortem 2026-11-29, examples from the L010/L011 run)."""
from ankiplusmcp.service import Service
from ankiplusmcp.validation import cloze_list_warnings, cloze_leak_warnings


def codes(text):
    return [code for code,_ in cloze_leak_warnings(text)+cloze_list_warnings(text)]


def test_shared_stem_between_siblings_leaks():
    text=('The <b>inferior constrictor</b> has two parts: {{c1::thyropharyngeus}} from the {{c2::thyroid}} cartilage '
          'and {{c3::cricopharyngeus}} from the {{c4::cricoid}} cartilage')
    leaks=cloze_leak_warnings(text)
    pairs={(m.split("'")[1],m.split("'")[3]) for _,m in leaks}
    assert ('thyroid','thyropharyngeus') in pairs and ('thyropharyngeus','thyroid') in pairs
    assert ('cricoid','cricopharyngeus') in pairs and ('cricopharyngeus','cricoid') in pairs
    assert 'LEAK' in codes('{{c1::Schilddrüse}} und {{c2::Schilddrüsenknorpel}}')
    assert not any({'thyroid','cricoid'} == {a,b} for a,b in pairs)


def test_contained_answer_and_stem_leaks():
    assert 'LEAK' in codes('{{c1::superior}} laryngeal nerve, a branch of the {{c2::superior laryngeal}} trunk')
    assert 'LEAK' in codes('The {{c1::vagus}} nerve; the vagus also supplies the larynx')
    assert 'LEAK' in codes('<b>Colipase</b> is secreted as {{c1::procolipase}} and activated by {{c2::trypsin}}')
    assert 'LEAK' in codes('{{c1::vagus::vagus nerve}} supplies the larynx')
    assert 'LEAK' in codes('{{c1::thyroid::think thyropharyngeus}} cartilage')


def test_unrelated_siblings_and_same_number_do_not_leak():
    assert codes('{{c1::Sodium}} enters through {{c2::channels}}') == []
    assert codes('Most dietary cholesterol is {{c1::free::free or esterified?}}') == []
    assert codes('{{c1::thyropharyngeus}} from the {{c1::thyroid}} cartilage') == []
    assert codes('{{c1::anterior}} and {{c2::anterolateral}} sulci') == []
    assert codes('{{c1::facial nerve}} supplies the stapedius; the {{c2::vagus nerve}} supplies the palate') == []
    assert codes('{{c1::superior laryngeal artery}} and {{c2::inferior laryngeal artery}}') == []
    assert 'LEAK' in codes('{{c1::cricoid cartilage}} gives origin to {{c2::cricopharyngeus}}')
    for text in ('{{c1::Lateral medullary}} syndrome causes ipsilateral Horner syndrome',
                 'Essential {{c1::tension}} headache is unrelated to hypertension',
                 '{{c1::Posterior}} and {{c2::posterolateral}} sulci',
                 'the {{c1::glossopharyngeal}} nerve and the other pharyngeal muscles'):
        assert codes(text) == [], text


def test_lists_of_three_or_more_items():
    for text in ('longitudinal muscles = {{c1::stylopharyngeus, palatopharyngeus and salpingopharyngeus}}',
                 'the 1st gap contains {{c1::LVP, TVP and auditory tube}}',
                 'three cell types = {{c1::serous, mucous and myoepithelial}}',
                 "Waldeyer's ring: {{c1::1 pharyngeal, 2 tubal, 2 palatine, 1 lingual}}",
                 'contents: {{c1::artery<br>vein<br>nerve}}'):
        assert 'LIST' in codes(text), text


def test_pairs_and_numbers_are_not_lists():
    for text in ('{{c1::serous and mucous}} acini', '{{c1::1,000}} mL per day', '{{c1::Na<sup>+</sup>/K<sup>+</sup>-ATPase}}',
                 '{{c1::adenosine triphosphate}}', '{{c1::2,3,7,8-TCDD}}'):
        assert 'LIST' not in codes(text), text


def test_check_cards_reports_warnings_not_blockers(tmp_path):
    s=Service(tmp_path/'work',[tmp_path]); w=s.store.create('cards')['id']
    cards=[{'id':'n1','kind':'cloze','notetype':'Cloze','deck':'T','tags':[],
            'fields':{'Text':'{{c1::thyropharyngeus}} from the {{c2::thyroid}} cartilage','Extra':'thyroid cartilage forms the laryngeal prominence'}},
           {'id':'n2','kind':'cloze','notetype':'Cloze','deck':'T','tags':[],
            'fields':{'Text':'three cell types = {{c1::serous, mucous and myoepithelial}}','Extra':''}},
           {'id':'n3','kind':'cloze','notetype':'Cloze','deck':'T','tags':[],
            'fields':{'Text':'<b>Sodium</b> crosses {{c1::channels}}','Extra':''}}]
    s.save_cards(w,cards,0)
    result=s.check_cards(w)
    found={(f['card_id'],f['code']) for f in result['findings']}
    assert ('n1','LEAK') in found and ('n2','LIST') in found
    assert not any(card=='n3' for card,_ in found)
    assert result['blockers']==0
    assert all(f['severity']=='warn' for f in result['findings'])
    s.close()
