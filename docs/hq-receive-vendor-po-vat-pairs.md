# HQ receive: VAT / non-VAT vendor PO groups (leading-7)

APMAS has **193** vendor code pairs that differ only by a leading `7`.
Runtime still uses **explicit** `hq_receive.vendor_po_groups` only (no prefix auto-guess).

## Grouped now (143 pairs → 286 rows)

Bill still posts to the selected `vendor_acctno`. Open-PO / ICLOW lookup expands to the `group_key` pool.
Merges into existing groups (no split): `SCL/7SCL -> 7SCL`, `SHSW2/7SHSW2 -> 7SHSW`, `SSW/7SSW -> 7SHSW`, `TYI/7TYI -> 7TYI`.

| Non-7 | With-7 | Group | Evidence |
|---|---|---|---|
| `AA` | `7AA` | `7AA` | force_same |
| `AAC` | `7AAC` | `7AAC` | name |
| `AIA` | `7AIA` | `7AIA` | tax |
| `AJ` | `7AJ` | `7AJ` | force_same |
| `AMS` | `7AMS` | `7AMS` | force_same |
| `ANGLO` | `7ANGLO` | `7ANGLO` | tax |
| `ANP` | `7ANP` | `7ANP` | force_same |
| `AR` | `7AR` | `7AR` | name |
| `ASP` | `7ASP` | `7ASP` | name |
| `AUTO` | `7AUTO` | `7AUTO` | tax |
| `BFC` | `7BFC` | `7BFC` | name |
| `BHS` | `7BHS` | `7BHS` | force_same |
| `BKS` | `7BKS` | `7BKS` | force_same |
| `CA` | `7CA` | `7CA` | force_same |
| `CAL` | `7CAL` | `7CAL` | force_same |
| `CDT` | `7CDT` | `7CDT` | force_same |
| `CKK` | `7CKK` | `7CKK` | force_same |
| `CMK` | `7CMK` | `7CMK` | tax |
| `CMT` | `7CMT` | `7CMT` | name |
| `CRM` | `7CRM` | `7CRM` | force_same |
| `CRMV` | `7CRMV` | `7CRMV` | name |
| `CSH` | `7CSH` | `7CSH` | force_same |
| `CSL` | `7CSL` | `7CSL` | force_same |
| `CTE` | `7CTE` | `7CTE` | name |
| `DL` | `7DL` | `7DL` | tax |
| `ECO` | `7ECO` | `7ECO` | name |
| `F1` | `7F1` | `7F1` | name |
| `FML` | `7FML` | `7FML` | name |
| `HHH` | `7HHH` | `7HHH` | tax |
| `HHL` | `7HHL` | `7HHL` | name |
| `HHT` | `7HHT` | `7HHT` | force_same |
| `HOR` | `7HOR` | `7HOR` | force_same |
| `IB` | `7IB` | `7IB` | force_same |
| `JA` | `7JA` | `7JA` | name |
| `JES` | `7JES` | `7JES` | force_same |
| `JPL` | `7JPL` | `7JPL` | force_same |
| `KBT` | `7KBT` | `7KBT` | name |
| `KBTK` | `7KBTK` | `7KBTK` | name |
| `KC` | `7KC` | `7KC` | force_same |
| `KCW` | `7KCW` | `7KCW` | name |
| `KCW1` | `7KCW1` | `7KCW1` | name |
| `KCY` | `7KCY` | `7KCY` | force_same |
| `KMK` | `7KMK` | `7KMK` | name |
| `KNH` | `7KNH` | `7KNH` | name |
| `KPR` | `7KPR` | `7KPR` | tax |
| `KRR` | `7KRR` | `7KRR` | name |
| `KSC` | `7KSC` | `7KSC` | force_same |
| `KSIAM` | `7KSIAM` | `7KSIAM` | force_same |
| `KSV` | `7KSV` | `7KSV` | force_same |
| `KT` | `7KT` | `7KT` | name |
| `KTC` | `7KTC` | `7KTC` | force_same |
| `KTM` | `7KTM` | `7KTM` | name |
| `KTT` | `7KTT` | `7KTT` | tax |
| `KTW` | `7KTW` | `7KTW` | name |
| `LEK` | `7LEK` | `7LEK` | name |
| `LK` | `7LK` | `7LK` | force_same |
| `M&T` | `7M&T` | `7M&T` | force_same |
| `MAP` | `7MAP` | `7MAP` | name |
| `MC` | `7MC` | `7MC` | name |
| `MCP` | `7MCP` | `7MCP` | name |
| `MM` | `7MM` | `7MM` | tax |
| `MNY` | `7MNY` | `7MNY` | force_same |
| `MTECH` | `7MTECH` | `7MTECH` | force_same |
| `MTV` | `7MTV` | `7MTV` | tax |
| `NAS` | `7NAS` | `7NAS` | name |
| `NASS` | `7NASS` | `7NASS` | name |
| `NMN` | `7NMN` | `7NMN` | tax |
| `NOK` | `7NOK` | `7NOK` | force_same |
| `OR` | `7OR` | `7OR` | name |
| `ORS` | `7ORS` | `7ORS` | tax |
| `PA` | `7PA` | `7PA` | force_same |
| `PANA` | `7PANA` | `7PANA` | name |
| `PCT` | `7PCT` | `7PCT` | force_same |
| `PE` | `7PE` | `7PE` | name |
| `PPD` | `7PPD` | `7PPD` | force_same |
| `PPS` | `7PPS` | `7PPS` | name |
| `PPW` | `7PPW` | `7PPW` | name |
| `PRR` | `7PRR` | `7PRR` | name |
| `PW` | `7PW` | `7PW` | name |
| `PYA` | `7PYA` | `7PYA` | name |
| `QC` | `7QC` | `7QC` | name |
| `RAG` | `7RAG` | `7RAG` | name |
| `RMM` | `7RMM` | `7RMM` | name |
| `RPM` | `7RPM` | `7RPM` | name |
| `SAE` | `7SAE` | `7SAE` | name |
| `SAKURA` | `7SAKURA` | `7SAKURA` | name |
| `SAP` | `7SAP` | `7SAP` | force_same |
| `SBP` | `7SBP` | `7SBP` | name |
| `SCL` | `7SCL` | `7SCL` | name |
| `SCM` | `7SCM` | `7SCM` | name |
| `SF` | `7SF` | `7SF` | name |
| `SHCO` | `7SHCO` | `7SHCO` | tax |
| `SHSW2` | `7SHSW2` | `7SHSW` | name |
| `SKHM` | `7SKHM` | `7SKHM` | name |
| `SKKS` | `7SKKS` | `7SKKS` | tax |
| `SKT` | `7SKT` | `7SKT` | name |
| `SM` | `7SM` | `7SM` | name |
| `SMM` | `7SMM` | `7SMM` | name |
| `SMS` | `7SMS` | `7SMS` | force_same |
| `SMY` | `7SMY` | `7SMY` | name |
| `SPG` | `7SPG` | `7SPG` | name |
| `SRC` | `7SRC` | `7SRC` | name |
| `SRI` | `7SRI` | `7SRI` | name |
| `SRR` | `7SRR` | `7SRR` | name |
| `SSW` | `7SSW` | `7SHSW` | name |
| `SSY` | `7SSY` | `7SSY` | force_same |
| `SSY1` | `7SSY1` | `7SSY1` | force_same |
| `STKG` | `7STKG` | `7STKG` | tax |
| `STP` | `7STP` | `7STP` | name |
| `STW` | `7STW` | `7STW` | tax |
| `SUG` | `7SUG` | `7SUG` | tax |
| `SY` | `7SY` | `7SY` | name |
| `TBI` | `7TBI` | `7TBI` | name |
| `TCE` | `7TCE` | `7TCE` | name |
| `TCL` | `7TCL` | `7TCL` | force_same |
| `TE` | `7TE` | `7TE` | name |
| `TH` | `7TH` | `7TH` | name |
| `TLT` | `7TLT` | `7TLT` | name |
| `TOP` | `7TOP` | `7TOP` | force_same |
| `TRW` | `7TRW` | `7TRW` | force_same |
| `TS` | `7TS` | `7TS` | name |
| `TSPP` | `7TSPP` | `7TSPP` | name |
| `TT` | `7TT` | `7TT` | tax |
| `TVK` | `7TVK` | `7TVK` | name |
| `TWY` | `7TWY` | `7TWY` | force_same |
| `TYI` | `7TYI` | `7TYI` | force_same |
| `TYS` | `7TYS` | `7TYS` | force_same |
| `UK` | `7UK` | `7UK` | tax |
| `VC` | `7VC` | `7VC` | name |
| `VNS` | `7VNS` | `7VNS` | force_same |
| `VP` | `7VP` | `7VP` | name |
| `WK` | `7WK` | `7WK` | force_same |
| `WT` | `7WT` | `7WT` | name |
| `WTN` | `7WTN` | `7WTN` | name |
| `WTT` | `7WTT` | `7WTT` | tax |
| `YRR` | `7YRR` | `7YRR` | name |
| `YS` | `7YS` | `7YS` | name |
| `ททว` | `7ททว` | `7ททว` | name |
| `ทย` | `7ทย` | `7ทย` | name |
| `ทร` | `7ทร` | `7ทร` | tax |
| `ธนก` | `7ธนก` | `7ธนก` | tax |
| `รทว` | `7รทว` | `7รทว` | name |
| `รพ` | `7รพ` | `7รพ` | tax |

## Needs review (50 pairs)

Left ungrouped: different trade names, rebrands, or uncertain same-shop evidence.

| Non-7 | With-7 | Names |
|---|---|---|
| `333` | `7333` | พี.เจ คลัทช์ (เฮียชิต 333 อาซาฮี) / บริษัท พี.เจ.บี.เอ็นเตอร์ไพรส์ จำกัด (สำนักงานใหญ่) |
| `3K` | `73K` | บริษัท ผลิตภัณฑ์ 3 เค จำกัด / บริษัท ไทย เอ็นเนอร์จี สโตเรจ เทคโนโลยี จำกัด (มหาชน) |
| `ADLER` | `7ADLER` | บริษัท อัดเลอร์เทค จำกัด / บริษัท เพกาซัส แลนด์เทคนิค จำกัด (สำนักงานใหญ่) |
| `BCP` | `7BCP` | บริษัท บางจากปิโตรเลียม จำกัด / บริษัท บางจาก คอร์ปอเรชั่น จำกัด (มหาชน) |
| `BK` | `7BK` | บี.เค. แทรคเตอร์ (อะไหล่ FORD kubota yanma) / บริษัท กรุงเทพออโตแมช จำกัด |
| `BNT` | `7BNT` | บ.บอร์เนียว เทคนิเคิล จก. อะไหล่รถยนต์ / บริษัท บอร์เนียว เทคนิเคิล (ประเทศไทย) จำกัด (สำนักงานใหญ่) |
| `BONUS` | `7BONUS` | โบนัสฮาร์ดแวร์ / หจก.บี.เอ็น.คัลเลอร์เวิลด์ (สำนักงานใหญ่) |
| `CERA` | `7CERA` | บ. ซีร่า อินดัสเทรียล จำกัด / บริษัท เอส.บี.-ซีร่า จำกัด (สำนักงานใหญ่) |
| `CSHN` | `7CSHN` | บ. เอ็น.พี. ออโต้พาร์ท จำกัด / จิ้นเซ่งฮวด NS |
| `FT` | `7FT` | บริษัท เอส เอส เอ็ม คลังแทรคเตอร์ จำกัด (FARM TECH) / บริษัท เอส เอส เอ็ม อิมปอร์ต เอ็กซ์ปอร์ต จำกัด (สนญ.) |
| `GM` | `7GM` | จี.เอ็ม.(เฮียเซี้ยะ) / GM กลการ |
| `GS` | `7GS` | บ.สยามกลการอะไหล่ จำกัด / บริษัท สยามยีเอสเซลล์ จำกัด (สำนักงานใหญ่) |
| `JJY` | `7JJY` | จ.เจริญอะไหล่ยนต์ (j.j.y. autopart) / บจก. เจเจวาย ออโต้ เวิร์คส์ (สำนักงานใหญ่) |
| `KA` | `7KA` | บ.คลีนออล (ประเทศไทย) จำกัด / บริษัท เค.แอร์ 168 จำกัด |
| `KCR` | `7KCR` | ร้านกิจเจริญ โฟคลิป / บริษัท กิจเจริญแม่แรง จำกัด |
| `KMT` | `7KMT` | กมลเทรดดิ้ง / บริษัท กมลอินดัสตรี จำกัด (สำนักงานใหญ่) |
| `MKV` | `7MKV` | บริษัท ธรวิทย์ เทรดดิ้ง จำกัด / บริษัท มงคลวิวัฒน์พาณิชย์ จำกัด |
| `MSC` | `7MSC` | บริษัท เอ็ม.เอส.ซี. สแปร์ พาร์ทส (1999) จำกัด / บจก. มิตซู สแปร์พาร์ทส เอ็กซ์พอร์ทติ้ง (2012) (สำนักงานใหญ่) |
| `NSP` | `7NSP` | บ. เอ็ม ดี เค ออโต้พาร์ท จำกัด / บริษัท เอ็นเอสพี พาร์ท แอนด์ เซอร์วิส จำกัด |
| `NST` | `7NST` | บจก.นิวสตาร์ จีเนียนพาร์ท (NEW-Star) สำนักงานใหญ่ / บจก.นิวสตาร์ คอนเทนเนอร์ไลน์ (สำนักงานใหญ่) |
| `OFM` | `7OFM` | ออฟฟิศเมท / บริษัท ซีโอแอล จำกัด (มหาชน) สำนักงานใหญ่ |
| `PB` | `7PB` | PB  คลองหาด / บริษัท เดชณรงค์ แทรคเตอร์ จำกัด (สำนักงานใหญ่) |
| `PIT` | `7PIT` | พิท อิน ออโต้ (ศูนย์รวมอะไหล่สำหรับรถญี่ปุ่นและรถยุโรป) / บริษัท เอส เอ็ม พี อินดัสทรี จำกัด (สำนักงานใหญ่) |
| `PK` | `7PK` | ภาคิณ ลูกปืน / บริษัท ภาคิน อิมปอร์ต แอนด์ เอ็กซ์ปอร์ต จำกัด (สำนักงานใหญ่) |
| `POP` | `7POP` | ช.กลการ / บริษัท ชลิต อินดัสทรี จำกัด (สำนักงานใหญ่) |
| `PT` | `7PT` | บ.โปรไทยประดับยนต์ จำกัด / บริษัท พีที ประโยชน์แทรกเตอร์ จำกัด (สำนักงานใหญ่) |
| `RR` | `7RR` | บ.รุ่งโรจน์ไฮโดรลิค จำกัด / บริษัท รุ่งโรจน์อะไหล่ จำกัด (สำนักงานใหญ่) |
| `S.PRY` | `7S.PRY` | ส.ไพโรจน์อะไหล่ยนต์ / บจก. เอส.พี.อาร์.วาย ออโต้พาร์ท (สำนักงานใหญ่) |
| `SC` | `7SC` | บริษัท ชนะกิจ จำกัด / บริษัท เอส ซี เปเปอร์-แพ็ค จำกัด (สำนักงานใหญ่) |
| `SCE` | `7SCE` | บริษัท สยามชัยคาร์อีควิปเมนท์ จำกัด / ห้างหุ้นส่วนจำกัด ซีลเซ็นเตอร์ (สำนักงานใหญ่) |
| `SCH` | `7SCH` | ทรัพย์ชัยอะไหล่ยนต์ / บริษัท สแกน ไฮเทค จำกัด |
| `SHOPEE` | `7SHOPEE` | SHOPEE สั่งของออนไลน์ / Shopee (Thailand) Co., Ltd.(Head Office) |
| `SKW` | `7SKW` | สงวนวงศ์ อะไหล่ FORD / บริษัท กรุงเทพสงวนวงศ์ จำกัด (สำนักงานใหญ่) |
| `SL` | `7SL` | บริษัท เอส.แอล.เรดิเอเตอร์ จำกัด / บริษัท 88 สมุทรปราการ จำกัด (สำนักงานใหญ่) |
| `SP` | `7SP` | บ.แสงอาร์โฟรดักส์ จำกัด / บริษัท ซุปเปอร์ซิป จำกัด (สำนักงานใหญ่) |
| `SRW` | `7SRW` | เสรีวัฒนา เอนเทอไพรซ / ห้างหุ้นส่วนจำกัด เอส.อาร์. วินเนอร์ เอ็นจิเนียริ่ง (สนญ.) |
| `SSK` | `7SSK` | เอส.เอส.เค ออโต้พาร์ท / บริษัท เอส.เอส.เค เพาเวอร์ พาร์ท จำกัด (สำนักงานใหญ่) |
| `STK` | `7STK` | บ. สินถาวรกลการ จำกัด / หจก. อริยะ เอส.ที.เค. |
| `STT` | `7STT` | บริษัท เอส ที เค กรุ๊ป 2008 จำกัด / บริษัท เอส ที ที คอมเมอร์เชียล จำกัด |
| `SYK` | `7SYK` | สามย่านกลการ แกลง คาสตรอล / บริษัท เอส วาย เค แฟคตอรี่ แอนด์โปรดักส์ จำกัด(แนส ออยล์) |
| `TC` | `7TC` | ร้านไทยเจริญ / บจก.กรุงไทยธุรกิจ ลีสซิ่ง |
| `TCC` | `7TCC` | เทียนชัยนครปฐม (อีสเทริ์น) / ห้างหุ้นส่วนจำกัด ที ซี เซลล์ |
| `TPS` | `7TPS` | แบตเตอรี่ TPS / บ.ทีพีเอส โปรดักท์ เซลล์ จำกัด |
| `TR` | `7TR` | บริษัท ไทย วี.พี. ออโต้เซอร์วิส จำกัด / บริษัท ไทยเร้นท์อะคาร์ (1978) |
| `TRG` | `7TRG` | ที.อาร์.กรุ๊ป / บริษัท ที อาร์ แมชชีนทูลส์ จำกัด |
| `TSV` | `7TSV` | TSV เฮียตี้ส่วนตัว / บริษัท ที เอส วี แลนด์ 1990 จำกัด (สำนักงานใหญ่) |
| `YK` | `7YK` | หจก.เอส.เค.ที. แมชชีนทูลส์ / บริษัท ย่งกี่ จำกัด (สำนักงานใหญ่) |
| `YM` | `7YM` | หจก.ยันม่าร์แทรกเตอร์ อุทัยธานี / หจก. ยันม่าร์สกลนคร (สำนักงานใหญ่) |
| `YSR` | `7YSR` | บริษัท ยนต์เสรี (1997) จำกัด / บริษัท ยนต์เสรี (1987) จำกัด (สำนักงานใหญ่) |
| `รกชม` | `7รกชม` | โรงกลึงชัยมอเตอร์ P.T. / ร้าน ชัยมอเตอร์ พุเตย |
