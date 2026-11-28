# SPDX-License-Identifier: AGPL-3.0-only
"""Synthetic local catalogs validate rendering, not live machine-translation quality."""
import json
from pathlib import Path
import sys
import unicodedata
import pymupdf as fitz
from translate_pdf import translate
from providers import CatalogTranslator
from languages import LANGUAGES

# order/title, delivery paragraph, item, quantity, total, lamp, cable
CASES={
'ru':['ЗАКАЗ','Доставка за 15 дней. Гарантия: 12 месяцев.','Товар','Количество','Итого','Настольная лампа','Запасной кабель'],
'ky':['БУЮРТМА','Жеткирүү: 15 күн. Кепилдик: 12 ай.','Товар','Саны','Жалпы','Үстөл чырагы','Кошумча кабель'],
'kk':['ТАПСЫРЫС','Жеткізу: 15 күн. Кепілдік: 12 ай.','Тауар','Саны','Барлығы','Үстел шамы','Қосымша кабель'],
'uz':['BUYURTMA','Yetkazish: 15 kun. Kafolat: 12 oy.','Mahsulot','Miqdor','Jami','Stol chirog‘i','Zaxira kabel'],
'uz_cyrl':['БУЮРТМА','Етказиш: 15 кун. Кафолат: 12 ой.','Маҳсулот','Миқдор','Жами','Стол чироғи','Захира кабель'],
'tg':['ФАРМОИШ','Таҳвил: 15 рӯз. Кафолат: 12 моҳ.','Мол','Миқдор','Ҳамагӣ','Чароғи рӯйимизӣ','Сими эҳтиётӣ'],
'az':['SİFARİŞ','Çatdırılma: 15 gün. Zəmanət: 12 ay.','Məhsul','Miqdar','Cəmi','Masa lampası','Ehtiyat kabel'],
'hy':['ՊԱՏՎԵՐ','Առաքում՝ 15 օր։ Երաշխիք՝ 12 ամիս։','Ապրանք','Քանակ','Ընդամենը','Սեղանի լամպ','Պահեստային մալուխ'],
'be':['ЗАКАЗ','Дастаўка: 15 дзён. Гарантыя: 12 месяцаў.','Тавар','Колькасць','Усяго','Настольная лямпа','Запасны кабель'],
'ka':['შეკვეთა','მიწოდება: 15 დღე. გარანტია: 12 თვე.','საქონელი','რაოდენობა','სულ','მაგიდის სანათი','სათადარიგო კაბელი'],
'uk':['ЗАМОВЛЕННЯ','Доставка: 15 днів. Гарантія: 12 місяців.','Товар','Кількість','Разом','Настільна лампа','Запасний кабель'],
'en':['ORDER','Delivery: 15 days. Warranty: 12 months.','Item','Quantity','Total','Desktop lamp','Spare cable'],
'zh':['订单','交货：15天。保修：12个月。','商品','数量','合计','台灯','备用电缆'],
'ko':['주문','배송: 15일. 보증: 12개월.','제품','수량','합계','탁상용 램프','예비 케이블'],
'tr':['SİPARİŞ','Teslimat: 15 gün. Garanti: 12 ay.','Ürün','Miktar','Toplam','Masa lambası','Yedek kablo'],
'de':['BESTELLUNG','Lieferung: 15 Tage. Garantie: 12 Monate.','Artikel','Menge','Gesamt','Tischlampe','Ersatzkabel'],
'ar':['طلب توريد','التسليم: 15 يوماً. الضمان: 12 شهراً.','المنتج','الكمية','الإجمالي','مصباح مكتبي','كابل احتياطي'],
'ja':['注文','納期：15日。保証：12か月。','商品','数量','合計','卓上ランプ','予備ケーブル'],
'fr':['COMMANDE','Livraison : 15 jours. Garantie : 12 mois.','Article','Quantité','Total','Lampe de bureau','Câble de rechange'],
'es':['PEDIDO','Entrega: 15 días. Garantía: 12 meses.','Artículo','Cantidad','Total','Lámpara de mesa','Cable de repuesto'],
'it':['ORDINE','Consegna: 15 giorni. Garanzia: 12 mesi.','Articolo','Quantità','Totale','Lampada da tavolo','Cavo di ricambio'],
'pt':['PEDIDO','Entrega: 15 dias. Garantia: 12 meses.','Produto','Quantidade','Total','Lâmpada de mesa','Cabo sobressalente'],
}

def norm(value):
    return ''.join(unicodedata.normalize('NFKC',value or '').split()).replace('\u00ad','')

def verify_result(original,result,lang,preview):
    with fitz.open(result) as doc,fitz.open(original) as source:
        assert len(doc)==len(source)==1
        table=max(doc[0].find_tables().tables,key=lambda t:t.row_count*t.col_count)
        values=table.extract();c=CASES[lang]
        assert len(values)==4 and all(len(row)==3 for row in values)
        expected=[[c[2],c[3],c[4]],[c[5],'120','2,400.00'],[c[6],'40','160.00'],[c[4],'160','2,560.00']]
        for row,wanted in zip(values,expected):
            for text,word in zip(row,wanted):
                assert norm(text)==norm(word) or (lang=="ar" and norm(text[::-1])==norm(word)),(lang,text,word)
        assert '\ufffd' not in doc[0].get_text()
        for paragraph in c[:2]:
            assert norm(paragraph) in norm(doc[0].get_text()),(lang,paragraph,'paragraph missing')
        def lines(page):return sorted(tuple(tuple(p) for p in i[1:]) for d in page.get_drawings() if d['type']=='s' for i in d['items'] if i[0]=='l')
        assert lines(doc[0])==lines(source[0])
        doc[0].get_pixmap(matrix=fitz.Matrix(1.2,1.2)).save(preview)

def verify(root,targets):
    root=Path(root);root.mkdir(parents=True,exist_ok=True)
    original=Path('/fixtures/en.pdf')
    keys=['SUPPLY PROPOSAL','Delivery within 15 days. Warranty: 12 months.','Item','Quantity','Total','Desktop lamp','Replacement cable']
    report=[]
    for lang in targets:
        try:
            catalog=root/f'{lang}.json';catalog.write_text(json.dumps(dict(zip(keys,CASES[lang])),ensure_ascii=False))
            result=translate(original,root/lang,'en',lang,Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'),Path('/assets'),CatalogTranslator(catalog))
            verify_result(original,root/lang/'translated.pdf',lang,root/f'{lang}.png')
            report.append({'language':lang,'passed':True,'cells':12})
        except Exception as exc:
            report.append({'language':lang,'passed':False,'error':str(exc)})
        print(json.dumps(report[-1],ensure_ascii=False),flush=True)
        (root/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    if not all(r['passed'] for r in report):sys.exit(1)
if __name__=='__main__':verify(sys.argv[1],sys.argv[2:] or LANGUAGES)
