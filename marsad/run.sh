#!/usr/bin/env bash
# يعيد بناء بيانات OV360 من أرشيف المستودع. يُشغَّل من جذر المستودع.
set -euo pipefail
export MARSAD_WORK=${MARSAD_WORK:-marsad/work}
W=$MARSAD_WORK
pip install -q -r marsad/requirements.txt
python3 marsad/pipeline/fetch.py
python3 marsad/pipeline/extract_excel.py $W/files/bulletin_new.xlsx "bulletin new" $W/nov.json
python3 marsad/pipeline/extract_excel.py $W/files/bulletin_prev.xlsx "bulletin prev" $W/oct.json
python3 marsad/pipeline/checks.py $W/nov.json $W/oct.json $W/checks.json
python3 marsad/pipeline/yearbook.py $W/files/yearbook.pdf $W/yb_all.json
python3 marsad/pipeline/build_data.py
# جداول الكتاب السنوي من حدود خلاياها: الأسماء والأقسام والسنوات
python3 marsad/pipeline/yearbook_grid.py $W/files/yearbook.pdf $W/grid.json
python3 marsad/pipeline/yearbook_inds.py $W/grid.json marsad/yearbook.json
python3 marsad/pipeline/build_catalog.py
# يُحفظ بعد نجاح البناء فقط: الملفات التي بُني منها الإصدار الحالي (يستخدمه التشغيل الآلي ليعرف متى يعيد البناء)
cp $W/state.json marsad/state.json
[ -z "${CI:-}" ] || git add marsad/yearbook.json marsad/notes/yb_toc.json
echo "تم: site/marsad/data.json و site/marsad/catalog.json"
