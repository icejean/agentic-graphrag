#!/usr/bin/env python3
"""Generate paper/appendix-question-list-en.md — translated question list."""
import json, os

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

pilot = json.load(open(os.path.join(BASE, 'data/benchmark/stratified_sample20.json')))
scaled = json.load(open(os.path.join(BASE, 'data/benchmark/sample100.json')))
qa = json.load(open(os.path.join(BASE, 'data/qa_gold.json')))
byid = {q['id']: q for q in qa}
q34 = byid[34]

REGION = {'全国': 'national', '广东省': 'Guangdong', '深圳市': 'Shenzhen'}

TR = {
54: "A construction enterprise has multiple projects at the same prepayment location; each project does not exceed 100,000 yuan, but the total monthly sales exceed 100,000 yuan. Which amount is used as the standard?",
116: "For a taxpayer who issued a special VAT invoice before March 31, 2019 and needs to issue a red-letter invoice after April 1 due to sales allowances, suspension, or returns, how should this be handled?",
361: "Does a small-scale taxpayer who does not exceed the tax-exemption threshold need to pay VAT when issuing a unified motor vehicle sales invoice?",
642: "Which special-business invoices are included in the 'fully digitalized electronic invoice'? How is the total invoice quota adjusted?",
659: "Can heating expenses paid by an enterprise for its employees be deducted before tax as employee welfare expenses?",
698: "I am a small construction company in City A with construction projects in Cities B and C, and a small-scale VAT taxpayer filing quarterly. In Q1 2023, my company expects sales of 600,000 yuan, of which 400,000 yuan comes from the construction project in City B and 200,000 yuan from the project in City C. How should I pay VAT?",
1037: "An enterprise registered as a general taxpayer upon incorporation converted to a small-scale taxpayer in May 2019 under SAT Announcement No. 4 of 2019, and later re-registered as a general taxpayer in 2019 after its sales reached the general-taxpayer threshold due to business growth. Before December 31, 2020, if it meets the condition of cumulative sales below 5 million yuan over 12 consecutive months or four quarters, may it convert to a small-scale taxpayer again?",
1076: "I am a small-scale VAT taxpayer in Guangdong, mainly selling masks and other protective equipment. In March 2020, at the buyer's request, we issued a special VAT invoice at the 3% levy rate for one transaction, while other transactions were issued ordinary VAT invoices at the 1% levy rate as required. Can the transaction for which the special invoice was issued enjoy the preferential 1% levy rate?",
1225: "Can all payers enjoy the policy of temporarily reducing or exempting social insurance contributions?",
1503: "How is the vehicle purchase tax payable calculated?",
1526: "A taxpayer purchased immovable property in April 2019, obtained and authenticated a special VAT invoice noting 'amount 10 million yuan, tax rate 9%, tax amount 900,000 yuan'. How should the VAT return be completed?",
1722: "After the adjustment of the upper and lower limits of the employee basic pension insurance contribution base in Shenzhen in 2026, must enterprises pay the difference in contributions?",
1746: "For adult residents participating in resident basic medical insurance, what changes are there to the enrollment and payment method and period?",
1747: "What is the contribution standard for adult resident basic medical insurance for 2027?",
1776: "If resident basic medical insurance contributions for September to December 2026 were not paid on time, can they be paid retroactively?",
1779: "Starting September 2026, what changes are there to the enrollment and payment period for resident medical insurance (children and students)?",
1780: "After the adjustment of the enrollment and payment period for resident medical insurance (children and students), do the payment process and method change?",
1808: "Newly built or purchased houses of a taxpaying unit are exempt from house property tax for three years from the month following completion or purchase. What is the scope of 'newly purchased houses'?",
1849: "When a withholding agent withholds corporate income tax at source on income derived by a non-resident enterprise, is it calculated on tax-inclusive or tax-exclusive income?",
2013: "For families with divorce, restructuring, or similar circumstances, how is the children's education deduction applied?",
13: "Can a platform enterprise first report the income information of platform operators and practitioners, and then report their identity information?",
36: "A small-scale taxpayer filing quarterly had sales in January and registered for business suspension in February and March. Can it enjoy the quarterly 300,000-yuan VAT exemption policy?",
45: "My company is a small-scale taxpayer wholesaling motorcycles. When applying the small-scale taxpayer VAT exemption policy, how should motor vehicle invoices be issued?",
48: "My company is a small-scale VAT taxpayer filing monthly. In January 2023 we had 150,000 yuan of sales subject to the 3% levy rate, all invoiced on January 4 — 100,000 yuan of which as tax-exempt invoices and 50,000 yuan as ordinary VAT invoices at the 3% levy rate. Under the policy of collecting at a reduced rate of 1% (instead of 3%), how should the VAT return for January be filed?",
50: "For small-scale taxpayers, different filing periods may lead to different outcomes in enjoying the exemption policy. Can a small-scale taxpayer choose to file monthly or quarterly by itself?",
55: "When quarterly sales at the prepayment location do not exceed 300,000 yuan, can the prepaid tax be refunded?",
58: "I am a small company wholesaling goods and a small-scale VAT taxpayer filing monthly. In April, my company obtained 500,000 yuan from the sale of immovable property (tax-exclusive, same below) and 80,000 yuan from the sale of goods. Can my company enjoy the policy of VAT exemption for small-scale taxpayers with monthly sales below 100,000 yuan?",
95: "For a general VAT taxpayer whose taxable sale occurred in March 2019 but was not yet invoiced, if an invoice needs to be issued after April 1, 2019, should it be issued at the pre-adjustment or post-adjustment tax rate?",
96: "A general VAT taxpayer made a taxable sale at the end of March 2019 and issued a special VAT invoice. After April 1, 2019, the buyer notified that the goods needed to be returned, while the seller had not yet delivered the special VAT invoice to the buyer. How should the taxpayer issue the invoice?",
102: "After a taxpayer has a special VAT invoice issued on its behalf and then issues a red-letter (cancellation) invoice, if the quarterly sales do not exceed 300,000 yuan, can the tax already paid be refunded?",
125: "Enterprise A, a taxpayer under the additional VAT deduction policy for advanced manufacturing enterprises, was merged into Enterprise B and went through deregistration. Can its remaining additional deduction amount be carried over to Enterprise B for continued deduction, by reference to SAT Announcement No. 55 of 2012 on the handling of VAT input credit in asset restructuring?",
136: "My company recently applied for a VAT credit refund, which was approved by the tax authority, but we still owe corporate income tax. Can this refundable excess input VAT credit be used to offset the corporate income tax owed?",
153: "Currently, there are many preferential tax policies supporting small and micro enterprises, mainly including: small-scale VAT taxpayers with monthly sales below 100,000 yuan are exempt from VAT; taxable sales subject to the 3% levy rate are levied at a reduced rate of 1%; small-scale VAT taxpayers, small low-profit enterprises and individual industrial and commercial households enjoy a 50% reduction of the 'six taxes and two fees'; small low-profit enterprises compute taxable income at a reduced 25% and pay corporate income tax at the 20% rate; and individual industrial and commercial households enjoy a 50% reduction of individual income tax on annual taxable income up to 2 million yuan. In tax administration, some taxpayers artificially split their income to keep themselves in the 'small and micro enterprise' stage and continue enjoying these preferences, which runs counter to the policy's purpose of supporting enterprises to grow stronger. How should tax supervision be strengthened in this regard?",
171: "How should a platform enterprise providing infrastructure services for mini-programs report the tax-related information of mini-program operators?",
180: "A general VAT taxpayer purchasing agricultural products (not applying the pilot measures for deemed deduction of VAT input tax on agricultural products) may use which kinds of VAT deduction certificates to credit input tax?",
195: "The batteries produced by my company contain both lithium-ion and sodium-ion cells. Can we enjoy the consumption tax exemption policy for sodium-ion batteries?",
217: "In January 2026, my company acquired a piece of equipment for mixed use, put it into use that month, and booked it as a fixed asset with a book value of 10 million yuan. In February 2026, we first depreciated the equipment, with an adjusted depreciation period of 5 years. In March 2031, we carried out a capitalized renovation of the equipment; the renovation was completed and the equipment put into use in November 2031, with an additional book value of 7 million yuan and no change in use. Depreciation of the capitalized-renovation portion first begins in December 2031. From when does the adjusted depreciation period begin to run?",
218: "In March 2026, my company purchased timber to construct a building; the purchase amount was included in the building's book value as required, and we obtained an agricultural product sales invoice. After completion, the building is accounted for as a fixed asset. Does the input tax corresponding to the building include the input tax computed from the agricultural product sales invoice?",
251: "When applying for a VAT credit refund, my company met the requirement that 'the newly increased closing input VAT credit for each of the six consecutive months before the application is greater than zero, and the newly increased closing credit for the sixth month is not less than 500,000 yuan', and met other refund conditions. However, during the refund review, due to tax filing, inspection adjustments, assessment adjustments, approved export tax exemption-credit-refund amounts, or offsetting VAT owed, the closing input credit changed and no longer meets the requirement. Can we still proceed with the credit refund?",
265: "In August 2025, my company repaid in full the VAT amounts enjoyed since April 2019 under the refund-upon-collection and collect-first-refund-later policies. After the new credit refund policy takes effect on September 1, can we apply for a VAT credit refund?",
275: "Our bank is a county-level branch (general taxpayer) of Postal Savings Bank of China included in the 'agriculture, rural areas and farmers' financial business division reform. Can the interest income from loans issued by our bank apply the simplified taxation method?",
290: "Must a taxpayer enjoying the additional VAT deduction policy for advanced manufacturing enterprises submit a declaration to the tax authority?",
325: "My company is a branch registered as a general taxpayer. Can it apply for the 'six taxes and two fees' reduction and exemption?",
358: "I am a small-scale VAT taxpayer filing monthly, with monthly sales around 100,000 yuan, but when issuing invoices I cannot confirm whether the month's total income will exceed 100,000 yuan. To enjoy the small-scale taxpayer preferential policy, how should I issue invoices?",
373: "In the preferential tax policy for venture capital enterprises and angel investors, what are the conditions for a start-up technology-based enterprise?",
377: "My company meets the conditions for the urban land use tax reduction on land used for bulk commodity warehousing facilities by logistics enterprises. How should the tax reduction be filed, and what supporting materials are required?",
397: "My company enjoys the VAT refund-upon-collection preference. We filed refund-upon-collection sales in March 2019 and received the refund on April 5, 2019; later, due to product-structure adjustments, we no longer had refund-upon-collection business. Does my company meet the credit-refund condition of 'not enjoying the refund-upon-collection or collect-first-refund-later policy since April 1, 2019'?",
401: "My company is a general VAT taxpayer engaged in industrial production. Early this year, to make full use of the waste heat and residual pressure generated in industrial production, we added equipment to produce 'electricity and heat' from 'waste heat and residual pressure', improving enterprise efficiency while comprehensively utilizing resources. However, since there is no purchase of 'waste heat and residual pressure' from outside in the entire production process, we cannot obtain corresponding invoices or vouchers. Can my company enjoy the resource comprehensive utilization refund-upon-collection policy under Announcement No. 40?",
403: "My company produces recycled plastic products, with raw materials mainly from waste plastics. It is a general VAT taxpayer meeting the conditions of MOF/STA Announcement No. 40 of 2021, applying the 70% refund-upon-collection policy for comprehensive resource utilization. In January 2022, we purchased 1.1 million yuan of waste plastics, all without invoices or qualifying vouchers, and did not produce due to equipment upgrades. In the March 2022 period, we used the waste plastics purchased in January to produce recycled plastic products, with sales of 1 million yuan (tax-exclusive, same below), output tax of 130,000 yuan, and input tax of 30,000 yuan. That month we also purchased another batch of waste plastics totaling 800,000 yuan, of which 200,000 yuan was not supported by invoices or qualifying vouchers. How should we calculate the refund-upon-collection amount for the March 2022 period?",
477: "If a taxpayer has not actually received a refund under the refund-upon-collection policy, does it count as 'not enjoying refund-upon-collection', and can the excess input VAT credit be refunded?",
480: "After a general VAT taxpayer receives a refunded excess input VAT credit, how should it be accounted for?",
495: "Can a small-scale taxpayer with monthly sales not exceeding 100,000 yuan give up using the VAT invoice management system?",
503: "What is the pre-tax deduction ratio for employee education expenses?",
537: "How does a region intending to implement the departure tax refund policy file with the Ministry of Finance, the General Administration of Customs, and the State Taxation Administration?",
557: "For products meeting chemical industry standards such as DTY oil agents, industrial isohexane, and N-type rubber plasticizers, are they 'products meeting petrochemical industry standards' under Article 1(2) of SAT Announcement No. 47 of 2012 on consumption tax policies?",
635: "Wages and salaries accrued in December of the current year but paid in January of the following year — can they be deducted before corporate income tax in the current year?",
641: "A quick guide: how does a taxpayer issue a red-letter fully digitalized electronic invoice?",
655: "If an enterprise meets the conditions for both the super deduction of R&D expenses and the small low-profit enterprise preference, can both preferences be enjoyed simultaneously?",
672: "My company is a small-scale VAT taxpayer retailing motorcycles, with monthly sales around 100,000 yuan. In May 2023, when issuing invoices to customers, we could not confirm whether we could enjoy the monthly-sales-below-100,000-yuan exemption. To enjoy the newly issued small-scale taxpayer preference, how should the unified motor vehicle sales invoice be issued?",
679: "My unit is a technology services enterprise. In 2023, it incurred 10 million yuan of R&D expenses charged to current profit or loss. How much can be deducted before tax?",
690: "When an enterprise has taxable business with an individual, what kind of voucher should it obtain for pre-tax deduction?",
701: "My company is a small-scale VAT taxpayer filing monthly. In January 2023 we had 150,000 yuan of sales subject to the 3% levy rate, all invoiced on January 4 — 100,000 yuan as tax-exempt invoices and 50,000 yuan as ordinary VAT invoices at 3%. Under the policy of collecting at a reduced rate of 1%, how should the VAT return for the January tax period be filed?",
734: "After the implementation of the MOF/STA/MOHURD Announcement on improving tax policies for housing rental, what changes are there to the house property tax policy for leasing houses?",
746: "Which taxpayers may apply the newly issued VAT credit refund policy?",
767: "My company paid tax in Country A on income derived from Country A under Country A's tax law, but under the tax treaty between China and that country, the income should be taxed only in China. Can this tax be credited domestically?",
834: "My company is a manufacturing enterprise. In 2021, R&D produced an intangible asset, but the main business income accounted for less than 50% of revenue in 2021. Can this intangible asset still be amortized at 200% before tax?",
842: "I am a small trading company in Tianjin and a small-scale VAT taxpayer filing quarterly. In Q1 2021, my company obtained 2 million yuan of tax-exclusive sales from selling goods. How should we calculate and pay VAT?",
858: "My company produces anti-HIV drugs. Can we continue to enjoy the VAT exemption policy in 2021? In January–February 2021, we already paid VAT at the applicable rate on drug sales and issued special VAT invoices. How can we enjoy the exemption policy?",
861: "I run a clinical laboratory center whose main business is providing medical testing and other services to hospitals and other institutions; during the COVID-19 pandemic, we repeatedly undertook government-assigned mass screening. Previously, under Article 2 of MOF/STA Notice No. 20 of 2019, the medical services we provide to hospitals could enjoy the VAT exemption. After this policy expires at the end of 2020, can my center continue to enjoy the exemption?",
876: "For 2020, how is individual income tax computed and withheld on an annual one-time bonus received by a resident individual?",
889: "To which tax authority should I file the 2020 annual reconciliation?",
909: "What should be noted when issuing and using motor vehicle invoices in daily operations?",
913: "What is the basic process for an enterprise engaged in motor vehicle import to issue a motor vehicle invoice?",
981: "I am an individual industrial and commercial household in Jiangsu Province engaged in clothing retail and a small-scale VAT taxpayer filing quarterly. In July 2020 I sold 50,000 yuan of goods, sold nothing in August, expect 150,000 yuan of goods sales in September, and also 500,000 yuan of immovable property sales; no special invoices were issued for any of these. How should I calculate and pay VAT for Q3?",
995: "The policy of collecting three social insurance contributions at half the rate was due to expire in April 2020 and has now been extended to the end of June. Do those who have already paid need to apply for a refund?",
1003: "I am a company finance staff. I would like to know the specific provisions on the adjusted deferred payment and postponed payment periods for the three social insurance contributions.",
1015: "I am a small-scale VAT taxpayer in Shanghai filing quarterly, with business subject to the 3% levy rate. In Q2, the expected tax-exclusive sales are 250,000 yuan and no invoices were issued. How should the VAT return be filed for Q2?",
1020: "My company is an enterprise providing construction services in Chongqing and a small-scale VAT taxpayer filing quarterly. In Q2, we expect tax-inclusive income of 454,000 yuan, and we have a carried-over deduction item of 50,000 yuan from the beginning of the period. How should the 'VAT return (for small-scale taxpayers) — schedule' be computed and completed for the Q2 filing?",
1025: "I am an individual industrial and commercial household in Shandong Province providing freight transport services. Does the policy of withholding IIT at a uniform 0.5% of the invoice amount (for invoices issued on behalf) only run until May 2020? Can the withheld tax apply the newly issued policy of deferred IIT payment for individual industrial and commercial households?",
1066: "My company is a paper manufacturer established in October 2019 and registered as a general VAT taxpayer, with Q4 2019 sales of 1.5 million yuan. Affected by the pandemic, orders dropped sharply and Q1 2020 sales were only 700,000 yuan. After the conversion policy was issued, my company wants to convert to a small-scale taxpayer, but has been operating for less than 12 months. Can it convert to a small-scale taxpayer?",
1088: "For small-scale taxpayers outside Hubei selling used fixed assets from March to May, the original policy was to pay VAT at 3% reduced to 2%. Is VAT now directly collected at the 1% levy rate?",
1091: "For small-scale taxpayers outside Hubei filing quarterly, when filing Q1 VAT in April, how is the 300,000-yuan sales figure for enjoying the small and micro enterprise preference calculated?",
1099: "During the period when a company's social insurance contributions are deferred, how should employee resignation be handled, and will it cause a gap in social insurance contributions?",
1130: "My company has a national-level enterprise technology center and participates in the development of a COVID-19 vaccine. For R&D needs, we recently purchased some R&D equipment domestically. Can the VAT input tax contained in the equipment be refunded?",
1133: "My unit is a state-owned grain purchase and sales enterprise in Xiangyang, Hubei, undertaking grain storage. During the fight against COVID-19, to ensure the supply of living materials and stabilize market prices, we released a large amount of reserve grain to the market as deployed by the government. Is VAT payable on such business?",
1181: "I am a non-local registered resident. My child's school admission requires the parent to have paid social insurance continuously for 3 years in the working city. With this reduction/exemption of enterprise social insurance contributions, will my personal social insurance payments be interrupted?",
1189: "My company actively responded to the government's initiative to support work and production resumption and exempted tenants from 3 months of rent after the outbreak. Should the exempted rent be deemed sales and subject to VAT?",
1199: "Our company was only established in March 2020. Can we enjoy the policy of temporarily reducing/exempting enterprise social insurance contributions?",
1202: "The head office is a large enterprise. Under what standard does a non-independent-accounting branch enjoy the reduction/exemption preference?",
1216: "When the company paid contributions in February, it was not deducted through a bank account. How will it receive the reduction/exemption refund?",
1222: "The e-tax bureau now shows that social insurance contributions are temporarily not to be paid. When can they be paid? During this period, can the enterprise normally process employee additions and removals?",
1283: "My company bought masks, alcohol and other protective supplies for employees for COVID-19 protection, obtaining special VAT invoices at purchase. Does this input tax apply to the 'used for collective welfare' rule and thus cannot be credited?",
1321: "For the donation tax issues related to COVID-19 epidemic prevention and control under MOF/STA Announcement No. 9 of 2020, can the administration and policy issues be handled by reference to MOF/STA Announcement No. 99 of 2019? For example, if an employee gives donations to the company and the company makes a unified donation, how does the individual deduct before IIT? How is the amount of individually donated masks and other materials determined?",
1327: "A taxpayer issued special VAT invoices in January. Since they cannot be voided or red-lettered for now, the taxpayer plans to complete the issuance within one month after the VAT exemption policy expires, as required by the document. When filing the VAT return for the February period, can the taxpayer first file as exempt?",
1434: "For a taxpayer reporting continuing education for academic degrees, what is the special additional deduction standard?",
1475: "Can the cost paid for the first purchase of special tax-control-system equipment and the technical maintenance fee for the tax control system offset VAT?",
1522: "For a small-scale taxpayer with monthly sales not exceeding 100,000 yuan, when issuing an invoice, does the tax rate field show the actual levy rate or `***`?",
1543: "If an enterprise enjoyed the small low-profit enterprise CIT preference when making advance payments, but is found not to meet the conditions at the annual reconciliation, what should be done?",
1602: "My unit is a professional logistics enterprise occupying 9,000 square meters, with self-owned warehousing facilities mainly for storing vegetables, fruits and other agricultural products. Of this, the warehouse occupies 6,500 square meters, roads and loading/unloading areas 1,500 square meters, and office and living areas 1,000 square meters. How much area can enjoy the preference?",
1707: "If two people jointly rent housing, how should the housing rent expense deduction be handled?",
1766: "Starting September 2026, what changes are there to the enrollment and payment period for resident medical insurance (children and students)?",
1767: "After the adjustment of the enrollment and payment period for resident medical insurance (children and students), do the payment process and method change?",
1769: "For children and students who have completed resident basic medical insurance enrollment, does the tax authority provide batch deduction services during the centralized collection period?",
1784: "What is the contribution standard for resident medical insurance (children and students) for 2027?",
1787: "For newborns born in 2027 or later, what are the payment rules when completing resident basic medical insurance enrollment within 6 months of birth?",
1829: "When a head office and branch handle CIT consolidated filing and complete the 'CIT consolidated filing head office/branch information form', how should the 'cross-region transfer type' field be completed?",
1837: "A general taxpayer sells its own used fixed assets, using the simplified taxation method to compute VAT at the 3% levy rate reduced to 2%. How is the sales amount calculated?",
1847: "When a domestic enterprise distributes dividends to a foreign non-resident enterprise, must CIT be withheld and remitted? What is the tax rate?",
1874: "When a natural person applies in May to have an invoice issued on behalf for leasing immovable property for January–March 2026, why does it prompt 'overdue, please file separately' and require a late-payment surcharge?",
1886: "Can a foreign enterprise leasing housing in Shenzhen to an individual be subject to house property tax at a reduced 4% rate?",
1906: "Why cannot a tax payment certificate be issued in the nationally unified e-tax bureau (Shenzhen)?",
1917: "Does a grade-D taxpayer applying to increase the fully digitalized electronic invoice quota still need to prepay VAT?",
1949: "When filing IIT through the withholding end of the natural person e-tax bureau, why do some employees have the cumulative deduction directly computed at the 60,000-yuan standard from January, while others deduct 5,000 yuan per month?",
1965: "For a taxpayer applying the Accounting Standards for Business Enterprises, when completing financial statements, what should be filled in the 'current period amount' and 'prior period amount' of the income statement?",
1974: "When filing quarterly CIT advance payment, is the employee remuneration data filled in by the head office of a consolidated-filing enterprise the consolidated data of the head office and branches?",
}

assert set(TR) >= ({q['id'] for q in pilot} | {q['id'] for q in scaled}), "missing translations"

def esc(s):
    return s.replace('|', '\\|')

def table(title, lst):
    rows = sorted(lst, key=lambda q: q['id'])
    out = [f"### {title}", "", "| ID | Type | Region | Question |", "|---|---|---|---|"]
    for q in rows:
        out.append(f"| q{q['id']} | {q['answer_type']} | {REGION[q['region']]} | {esc(TR[q['id']])} |")
    return "\n".join(out)

doc = []
doc.append("# Appendix — Translated Question List")
doc.append("")
doc.append("Companion to *From Monolithic Optimization to Deterministic Governance: The Main Driver and Trust Guarantee for Stably Exceeding Experts in Agentic GraphRAG*.")
doc.append("")
doc.append("This appendix lists the question text (translated to English) of the two evaluation sets used in §5.2–§5.3. Only the question text is translated; the gold answers and reference answers are not translated.")
doc.append("")
doc.append("**Question types:** binary (yes/no), numeric (computation), semantic (reasoning), list (enumeration). **Regions:** national, Guangdong, Shenzhen. **Amounts** are in yuan (RMB).")
doc.append("")
doc.append("**A note on terminology.** The questions are authentic taxpayer questions from official tax-bureau Q&A, asked by ordinary taxpayers rather than tax, accounting, or legal professionals. Their wording is colloquial and their terminology loose; the translation follows this register, favoring accurate meaning over precisely standardized tax terminology.")
doc.append("")
doc.append(table("A. Pilot set (20 questions)", pilot))
doc.append("")
doc.append(table("B. Scaled set (100 questions)", scaled))
doc.append("")
doc.append("## Notes")
doc.append("")
doc.append("- The five questions **q698, q1076, q1225, q1722, q1779** appear in both the pilot and the scaled set.")
doc.append("- Two pairs of questions are textually identical in the dataset: **q1766 = q1779** and **q1767 = q1780**.")
doc.append("")

out = os.path.join(BASE, 'paper/appendix-question-list-en.md')
open(out, 'w', encoding='utf-8').write("\n".join(doc))
print(f"wrote {out}")

# ---- 中英对照版（逐题校对用） ----
def zh_en_block(q):
    zh = q['question'].replace('\n', ' ')
    return (f"### q{q['id']} · {q['answer_type']} · {REGION[q['region']]}\n\n"
            f"**中**：{zh}\n\n"
            f"**英**：{TR[q['id']]}\n")

zh_en = ["# 题目清单 · 中英对照（Question List — Chinese–English）",
         "",
         "> 115 个唯一题目（pilot 20 + scaled 100，5 题重叠）。仅列题面；gold/参考答案不翻。逐题校对译文用。",
         ">",
         "> **术语口径说明**：题面为真实纳税人提问（非税务、会计或法律专业人士），用词口语化、术语宽松；译文遵循同一语域，以意思准确为先，不强求术语精确。",
         "",
         "## A. Pilot set（20 题）", ""]
zh_en += [zh_en_block(q) for q in sorted(pilot, key=lambda x: x['id'])]
zh_en += ["## B. Scaled set（100 题）", ""]
zh_en += [zh_en_block(q) for q in sorted(scaled, key=lambda x: x['id'])]
zh_en += ["",
          "> 注：q698 / q1076 / q1225 / q1722 / q1779 在 pilot 与 scaled 各出现一次；q1766≡q1779、q1767≡q1780 同文重复。",
          ""]

out_zh_en = os.path.join(BASE, 'paper/appendix-question-list-zh-en.md')
open(out_zh_en, 'w', encoding='utf-8').write("\n".join(zh_en))
print(f"wrote {out_zh_en}")
print(f"pilot={len(pilot)}, scaled={len(scaled)}, unique={len(set(TR))}")
