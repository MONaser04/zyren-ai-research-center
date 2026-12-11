# استقصاء علمي هجين شامل (ZRC Hybrid Mode)
## مقارنة رياضية دقيقة لنقاط الضعف في تقليل التباين (variance reduction) بين ReSTIR GI و ReSTIR PT

**المشروع المعزول:** `path-tracing-neural-rendering` (نشِط تلقائياً — تطابق تام مع موضوع الاستقصاء)
**التاريخ:** 9 ديسمبر 2026
**الوضع:** هجين كامل — مكتبة ZRC المحلية أولاً (`zrc search`)، ثم إكمال النقص بالبحث الحي على الإنترنت (أوراق أكاديمية + مستودعات مفتوحة المصدر حتى ديسمبر 2026)، مع أرشفة كل مصدر جديد تلقائياً عبر `zrc ingest`، والتحقق البصري الفعلي من معادلات ملفات PDF عبر `zrc zoom` قبل كتابة أي معادلة.

---

## 0. الملخص التنفيذي

1. **ReSTIR GI** (Ouyang et al. 2021) يمدّ ReSTIR DI إلى الإضاءة غير المباشرة عبر **إعادة عينة مسار كامل (path resampling)** داخل **حاجز فضاء الشاشة (screen-space reservoirs)**، مع **دالة هدف قياسية (scalar target function)** وتنفيذه العملي مرجّح (biased) في التكرار الزماني/المكاني. ثغراته في تقليل التباين مؤكدة حرفياً في الورقة الأصلية: تحيز تغيّر الرؤية (visibility)، تفاقم التحيز على الأسطح اللامعة (glossy)، فشل إعادة الاستخدام المكاني للأجسام المرآتية (specular) والكاميرا السريعة، فشل الـ multi-bounce اللامع، ومخرجات **مترابطة (correlated)** تخالف فرض استقلالية العينات في مرشّحات مثل SVGF.
2. **ReSTIR PT** (Lin et al. 2022، بورقة GRIS) يعمّم ReSTIR على **كل أنواع المسارات** بـ **مقدر غير متحيز (unbiased)** وخرائط تحويل عشوائية (arbitrary shift maps)، بثمن: تخزين/إعادة لعب المسار الأساسي، **حاصل ضرب جاكوبي على كل رأس**، معايير إعادة ربط غامضة للمواد المركّبة (composite BSDFs)، ضوضاء انفرادية قرب حواف الهندسة، وتراكم ارتباط زماني يحتاج سقف ثقة `c_cap`.
3. **الخلاصة الرياضية:** طبيعتا الخلل مختلفتان: ReSTIR GI يخسر أساساً في **التحيز والارتباط** (bias/correlation)، بينما ReSTIR PT يخسر في **التكلفة والتفردية (singularity) وحدود قابلية إعادة الربط**. كلتاهما تعانيان من **تناقص العائد (diminishing returns)** في GRIS ما لم تكن `p̂ ∝ f` (نظرية تقارب GRIS، مُتحقّقة عبر zoom).
4. موجة 2024–2026 عالجت كل ثغرة تقريباً: MCMC / RGB ReSTIR / Blue-noise / ReSTCV (الارتباط واللون)، World-Space reservoirs (فضاء الشاشة)، Stochastic Pairwise MIS (kernel كبير غير متحيز)، Compatibility-Guided (اختيار الجيران)، ReSTIR PG / SMS-ReSTIR / ReSTIR BDPT (المسارات الصعبة)، ReSTIR PT Enhanced (التكلفة والجاكوبي والفصوص)، Reservoir Splatting / Multi-Layer / Ghost ReSTIR (الحركة والانفصال والوسائط الحجمية).

---

## 1. منهجية التنفيذ (Zero-CMD)

| المرحلة | الأمر المنفَّذ | النتيجة |
|---|---|---|
| 0. توجيه المشروع | `zrc project list` | المشروع النشِط `path-tracing-neural-rendering` مطابق — لا حاجة لإنشاء مشروع جديد |
| 1. الخزان المحلي | `zrc search` × 12 استعلاماً معزولاً على المشروع | كل الأوراق التأسيسية (2021–2026) متوفرة محلياً |
| 2. فحص الفجوات | `zrc search` + `websearch` | نقاط ناقصة فقط: مُلاحظات الدورة (course notes)، Wyman 2021، Reservoir Splatting، ToF ReSTIR، Blue-Noise Dithering |
| 3. الأرشفة | `zrc ingest` × 5 (انظر §8) | 5 مصادر جديدة أُضيفت للمشروع |
| 4. التحقق البصري | `zrc zoom` × 21 صفحة/تقطيع (انظر §9) | كل معادلة في §3 مكتوبة من مصدر PDF مؤرشف ومُتحقّق بصرياً |

---

## 2. خلفية: شجرة نسب العائلة

```
RIS (Talbot 2005, balance heuristic)
└── ReSTIR DI (Bitterli 2020) — خزانات مكانية/زمانية للإضاءة المباشرة
    ├── ReSTIR GI (Ouyang 2021) — path resampling في screen-space، هدف قياسي، منفَّذ متحيز عملياً
    └── GRIS (Lin 2022) — GRIS: UCW بدل PDF، خرائط تحويل، أوزان MIS المُعمَّمة
        └── ReSTIR PT (Lin 2022) — كل المسارات، غير متحيز، hybrid shift
            ├── Conditional RIS (Kettunen 2023) — UCW شرطي + إعادة استخدام suffix
            ├── [2024–2026] Area ReSTIR → Reservoir Splatting → ReSTIR PG → ReSTIR BDPT
            │   → ReSTIR PT Enhanced → Gradient-domain ReSTIR → ReSTIR LoD …
```

---

## 3. الإطار الرياضي (تحقّق بصري كامل عبر `zrc zoom` قبل الكتابة)

> كل معادلة أدناه مُقروءة فعلياً من صفحة PDF مؤرشف في `.zrc/blobs/` ومُرورها عبر `zrc zoom` (ملفات WebP في `.zrc/blobs/zoom_cache/`). أرقام المعادلات تشير إلى أرقام الورقة المصدرية.

### 3.1 تباين MIS — الرصيد التوازني (Balance Heuristic)

لنماذج `M` بتوزيعات `p₁…p_M` وأعداد `n₁…n_M`، وزنه الرصيد التوازني [Talbot 2005؛ مُتحقّق من صفحة 5 من `gris_restir_pt_2022`]:

$$
m_i(x) = \frac{p_i(x)}{\sum_{j=1}^{M} p_j(x)}, \qquad \sum_{i=1}^{M} m_i(x) = 1
$$

والمقدر المُجَمّع (معادلة MIS لتكامل `I = ∫ f`):

$$
\langle F \rangle = \sum_{i=1}^{M} \frac{1}{n_i}\sum_{j=1}^{n_i} m_i(X_{i,j})\,\frac{f(X_{i,j})}{p_i(X_{i,j})}
$$

### 3.2 RIS (Resampled Importance Sampling)

وزن RIS التقليدي [معادلة 2 في GRIS، صفحة 5]:

$$
W_Y = \frac{1}{\hat{p}(Y)} \sum_{j=1}^{M} \frac{\hat{p}(X_j)}{p(X_j)}
$$

حيث `Ŷ = T(X_S)` العينة المُختارة، `p̂` proxy PDF.

### 3.3 UCW — Unbiased Contribution Weight (تعريف GRIS)

**[التعريف 4.1 — GRIS، صفحة 5، المعادلة 8]** (ومطابقه التعريف 3.1 في Conditional RIS):

$$
\mathbb{E}\big[\, f(X)\, W_X \,\big] = \int_{\operatorname{supp}(X)} f(x)\, dx \quad \text{for any integrable } f:\Omega\to\mathbb{R}
$$

أي متغيّر عشوائي حقيقي `W_X` يحقق ذلك هو UCW؛ الـ PDF العادي هو حالة خاصة: `W_X = 1/p_X(X)`، ومنها:

$$
\mathbb{E}\big[\, W \mid X \,\big] = \frac{1}{p_X(X)} \quad \text{(المعادلة 9، GRIS ص.6)}
$$

### 3.4 إطار GRIS: أوزان إعادة العينة والمساهمة + جاكوبي خريطة التحويل

**وزن إعادة العينة (resampling weight)** — [GRIS معادلة 6 ص.5؛ و«ReSTIR PT Enhanced» معادلة 1 ص.3؛ و«Stochastic Pairwise MIS» معادلة 14 ص.4]:

$$
w_i = m_i(Y_i)\; \hat{p}(Y_i)\; W_{X_i}\; \left|\frac{\partial T_i}{\partial X_i}\right|, \qquad Y_i = T_i(X_i)
$$

**وزن المساهمة غير المتحيز للعينة المُخرجة** — [GRIS معادلة 22 ص.8]:

$$
W_Y = \frac{1}{\hat{p}(Y)} \sum_{j=1}^{M} w_j
$$

وهي في صيغتها التقديرية الأولى [GRIS معادلة 11–12 ص.6]: `W_Y = (1/M) Σⱼ wⱼ / w_S`، ونسختهما الدفاعية [GRIS معادلة 21 ص.7]:

$$
W_Y = \frac{c_S(Y)}{m_S(Y)}\cdot \frac{1}{\hat{p}(Y)} \sum_{j=1}^{M} w_j
$$

**خريطة التحويل (Shift Mapping) ومحدد جاكوبي** — [التعريف 4.2، GRIS ص.6]: خرائط تحويل `Tᵢ : D(Tᵢ) ⊂ Ωᵢ → Ω` تَبْعيَّة (bijective)، تُختار دوال المساهمة:

$$
g_i(x) = c_i(Y_i)\, f(Y_i)\, \left|\frac{\partial T_i}{\partial x}\right|, \qquad \sum_{i=1}^{M} c_i(Y) = 1, \qquad \sum_{i=1}^{M}\int_{\Omega_i} g_i(x)\,dx = \int_{\Omega} f(x)\,dx
$$

مع التصحيح الدفاعي عندما لا تكون العينة داخل النطاق [GRIS ص.6، المعادلات 13–15]:

$$
g_i(x) = 0 \;\; \text{if } x \notin D(T_i), \qquad \hat{p}_S = \hat{p} \cap \bigcup_i T_i\big(\operatorname{supp}(X_i)\big)
$$

وإذا سقطت كل الأوزان على صفر، تُعاد عينة "فراغ" (null-sample) خارج نطاق التكامل والتوزيع (`p̂(Y₀) = f(Y₀) = 0`).

### 3.5 Pairwise MIS (الصيغة الدفاعية العامة)

المتغيّر القياسي (canonical) `c` وغير القياسي `i ≠ c` مع أوزان الثقة `cᵢ` [مُتحقّق من صفحتَي 46–47 من `2023ReSTIR_Course_Notes` — المعادلات 7.3، 7.5–7.8، ومن صفحة 4 من `stochastic_pairwise_mis_2026`]:

الأساس (بدون proxy):

$$
m_i(x) = \frac{1}{M-1}\cdot\frac{p_i(x)}{p_i(x)+p_c(x)} \;\;(i\neq c), \qquad
m_c(x) = \frac{1}{M-1}\sum_{j\neq c}\frac{p_c(x)}{p_j(x)+p_c(x)}
$$

ثم تخفيض الوزن القياسي `1/(M-1)` لضمان تناظر التقنيات المتطابقة [معادلة 7.4 في الملاحظات]، ونسخة الـ proxy الدفاعية [معادلة 7.6]:

$$
m_i(x) = \frac{1}{M}\cdot\frac{\hat{p}_i(x)}{\hat{p}_i(x)+\hat{p}_c(x)/(M-1)} \;\;(i\neq c), \qquad
m_c(x) = \frac{1}{M}\left[\,1 + \sum_{j\neq c}\frac{\hat{p}_c(x)/(M-1)}{\hat{p}_j(x)+\hat{p}_c(x)/(M-1)}\,\right]
$$

والتعميم الكامل مع أوزان الثقة (defensive) — يطابق المعادلتين 11a/11b في Hedstrom et al. 2026 (مقتبسات من WKL*23):

$$
m_i(y) = \frac{\sum_{k\neq c}^{M} c_k}{\sum_{k=1}^{M} c_k}\cdot \frac{c_i\,\hat{p}_{\leftarrow i}(y)}{\sum_{k\neq c}^{M} c_k\,\hat{p}_{\leftarrow i}(y) + c_c\,\hat{p}_c(y)} \;\;(i\neq c)
$$

$$
m_c(y) = \frac{c_c}{\sum_{k=1}^{M} c_k} + \sum_{j\neq c}\frac{c_j}{\sum_{k=1}^{M} c_k}\cdot \frac{c_c\,\hat{p}_c(y)}{\sum_{k\neq c}^{M} c_k\,\hat{p}_{\leftarrow j}(y) + c_c\,\hat{p}_c(y)}
$$

**تكلفة:** التقييم العام يتطلب `O(M²)` لتقدير كل `p̂_{←i}` — وهذا بالضبط ما تعالجه «Stochastic Pairwise MIS» 2026 (انظر §7).

### 3.6 UCW الشرطي (Conditional RIS 2023)

**[التعريف 4.1 — Conditional RIS، صفحة 4، المعادلة 5]:**

$$
\mathbb{E}\big[\, f(X)\, W_{X\mid Y} \mid Y \,\big] = \int_{\operatorname{supp}(X\mid Y)} f(x)\, dx
$$

قاعدة الضبط المشتركة [المعادلات 6–7 والنظرية 4.1]:

$$
W_{X_1,X_2} = W_{X_1}\, W_{X_2\mid X_1}
$$

وهي أساس إعادة استخدام أجزاء المسار (suffix path reuse) في Conditional RIS 2023: إما `W_Y = (1/p̂(Y)) Σⱼ wⱼ` (معادلة 13) حيث `wᵢ, p̂` تعتمد ضمنياً على `Z`.

### 3.7 جاكوبي إعادة ربط المسار في ReSTIR GI (المعادلة 11)

[مُتحقّق من صفحة 6 من `restir_gi_2021` بتكبيرَين bbox]:

$$
\big|J_{q\to r}\big| = \frac{\big|\cos(\phi_2^{r})\big|}{\big|\cos(\phi_2^{q})\big|}\cdot \frac{\big\|x_1^{q}-x_2^{q}\big\|^{2}}{\big\|x_1^{r}-x_2^{q}\big\|^{2}}
$$

حيث `x₁^q, x₂^q` رأسا المسار المُعاد استخدامه، `x₁^r` نقطة الظهور في البكسل الهدف، و`φ₂^q, φ₂^r` الزاويتان المتكونتان عند العمود السطحي [KMA*15، المعادلة 13 في مرجعها]. **أهميته مُثبتة بصرياً في الشكل 7 من الورقة:** تجاهل الجاكوبي ⇒ عدم استمرارية إضاءة على الأرض ومبالغة في تقدير الإضاءة عند قاعدة الجدار؛ إدراجه يصحّح ذلك.

### 3.8 جاكوبي التحويل الهجين (Hybrid Shift) في ReSTIR PT

**[«ReSTIR PT Enhanced» — المعادلة 2، صفحة 4]**، لإعادة الربط من `y_{k−1}` إلى `x_k` في مساحة الزوايا الصلبة:

$$
\frac{\partial T}{\partial u} = \frac{p_{k-1}^{y}\big(\omega'_{k-1}\big)\; G\big(y_{k-1}\!\to\! x_k\big)\; p_{k}^{y}(\omega_k)}{p_{k-1}^{x}(\omega_{k-1})\; G\big(x_{k-1}\!\to\! x_k\big)\; p_{k}^{x}(\omega_k)}
$$

حيث `p_k^x(ω) ≡ p(ω_k | x_k, −ω_{k−1})`، و`ω'_{k−1} = y_{k−1} − x_k` اختصار، والعنصر الهندسي أحادي الجانب `G(x→y) = cos θ / ‖x−y‖²`. الجاكوبي = 1 إذا لم تحدث إعادة ربط.

**التحويل الهجين نفسه** (المنطق، صفحَتَي 3–4 من «ReSTIR PT Enhanced»، وصفحة 14 من GRIS): إذا تحقق رأسا `x_{k−1}, x_k` لمعايير إعادة الربط (الخشونة في كل فص BSDF) تُنفَّذ **إعادة الربط (reconnection)**؛ وإلا يُتبع المسار الجديد **بإعادة تشغيل عشوائي (random replay)** يعيد استخدام نفس الأرقام العشوائية `û` حرفياً. ونظراً لقرارات التحويل المحلية:

$$
J_{\text{full path}} = \prod_{v}\, \left|\frac{\partial T_v}{\partial x_v}\right|
$$

[GRIS §8.1، صفحة 14: «The Jacobian of the full path shift is the product of Jacobians from each vertex»].

### 3.9 نظرية تباين/تقارب GRIS (تناقص العائد)

**[النظرية 4.3.1 والمعادلة 29–30، GRIS ص.7–8]** مع `C_f` من التعريف 5.1 (`f(x) ≤ C_f p̂(x)`):

$$
\operatorname{Var}\big[f(Y)w_Y\big] \;\le\; \operatorname{Var}\!\left[\frac{f(X)}{\hat{p}(X)}\right] + b, \qquad b = C_f^{2}\sqrt{\operatorname{Var}\!\left[\textstyle\sum_i w_i\right]\Big(\|\hat{p}\|^{2} + 2\sqrt{\operatorname{Var}\!\left[\sum_i w_i\right]}\Big)}
$$

ونتيجتها التقاربية: **التقارب إلى تباين صفري بعيّنة واحدة يتحقق فقط إذا `p̂ ∝ f`**؛ وإلا فإن زيادة عدد العينات الداخلة تُعطي **عائداً متناقصاً** ما لم تُطابق دالة الهدف بشكل أفضل. هذه هي القاعدة التي تفسّر لماذا تفشِل إعادة الاستخدام الكبيرة من جيران عشوائيين، ولماذا لا يكفي توسيط الخزان وحده.

---

## 4. نقاط ضعف ReSTIR GI في تقليل التباين (مؤكدة من الورقة الأصلية مباشرة)

> كل بند هنا منقول حرفياً/شبه حرفياً من `pdf:restir-gi-2021-52a748cb` مع رقم الصفحة المُتحقّق منها بصرياً عبر `zrc zoom`.

**4.1 التحيز بسبب تغيّر الرؤية في إعادة الاستخدام المكاني** [ص.6–7، §4.3].
«إذا أُعيد استخدام عينات من خزان بكسل آخر ولا يغطي الـ source PDF لذلك البكسل مجال البكسل الحالي، يحدث تحيز... يمكن تصحيحه كاملاً بتتبع شعاع رؤية (visibility ray) — وهو السطر 18 من الخوارزمية 4 — أو تخفيضه باختبار تشابه هندسي بين البكسلات». الشكل 9 يُظهر أن التحيز يتركّز في الظلال، ويتفاقم حول أرجل الكرسي لأن دالة الهدف تتضمّن انعكاساً لامعاً وضعّ عينات حول اتجاه الانعكاس المِرآوي.

**4.2 تجاهل جاكوبي التحويل** [ص.6، شكل 7]: عدم إدراج `|J|` ⇒ عدم استمرارية إضاءة + مبالغة في تقدير الإضاءة عند قاعدة الجدار (انظر §3.7).

**4.3 حدود حاجز فضاء الشاشة (screen-space)** [ص.10، §6 Limitations]:
- كاميرا سريعة ⇒ بكسلات مرئية جديدة غير معنونة بما يكفي ⇒ ضوضاء عالية.
- الأجسام المِرآتية التامة (perfectly specular) المرئية مباشرة: يجب أن تكون نقطة الظهور عند أول جسم غير مِرآوي؛ وإلا «فإعادة الاستخدام المكاني أقل فعالية لأن نقاط الظهور المجاورة قد لا تكون متجاورة في المشهد».

**4.4 فشل الإضاءة غير المباشرة متعددة الارتدادات مع أسطح شديدة اللمعان** [ص.10]: «افتراضنا بتشتّت لامبرتياني في النقاط المعاينة غير دقيق في هذه الحالة، وإعادة استخدام عينة واحدة ذات مساهمة كبيرة في بكسل ما قد تقع خارج القبة المِرآوية (specular lobe) لبكسل آخر».

**4.5 المخرجات مترابطة (correlated) وتخالف فرض المُرشّحات** [ص.10]: «التكرار الزماني/المكاني يُخرج عينات مرتبطة... العديد من مرشّحات الزمكان مثل SVGF تفترض استقلالية الدخل؛ الارتباط قد يُسبب آثاراً بسبب تقدير غير دقيق للتباين وعرض النطاق».

**4.6 التحيز الزماني مقابل أداء** [ص.7، §6 Results + الشكل 10]: إعادة استخدام الخزان المكاني فقط تُخمّد التباين أسرع لكنها متحيزة؛ التصميم يبدّل بين الاثنين بحسب عدد العينات.

**4.7 العيوب البنيوية المشتركة مع العائلة (موثّقة في أدبيات 2024–2026):**
- **دالة هدف قياسية (luminance/scalar)** ⇒ ضوضاء لونية (color noise) في المشاهد متعددة الألوان — تعالجها RGB ReSTIR (2026) بخزانات لكل قناة.
- **إعادة الاستخدام من جيران قليلين عشوائيين**: قد لا يحتوي الجيران القليلون على عينات مساهمة ⇒ انخفاض الجودة نحو جودة العينة الواحدة؛ وتوسيع النواة يزيد تكلفة MIS تربيعياً `O(M²)` — تعالجها Stochastic Pairwise MIS (2026).
- **الاقتصار على screen-space** ⇒ فشل إعادة الاستخدام للمصادر البعيدة/خارج الشاشة — تعالجها أعمال فضاء العالم (Zhang & Wang 2023؛ Yuan et al. 2025).

**الموقف النظري:** ورقة GRIS تصف ReSTIR GI بأنها «precursor مُحسّن للتحيز (biased)» بينما ReSTIR PT «طريقة GI غير متحيزة better handles specular light transport thanks to supporting arbitrary shift maps» [ص.14 من `gris-restir-pt-2022`].

---

## 5. نقاط ضعف ReSTIR PT في تقليل التباين (مؤكدة نصياً)

**5.1 تكلفة تخزين/إعادة لعب المسار الأساسي** — يُخفّفها فقط حسناً «ReSTIR PT Enhanced» 2026: يعيد حساب رأس إعادة الربط مسبقاً (`x_k` أول زوج يحقق معايير الربط)، ويخفض إلى النصف كلفة إعادة الاستخدام المكاني باختيار جيران متبادل (neighbor pairing) + طفرات مكانية مُفرّقة تُوفّر 50%، ويجعل الطريقة 2–3× أسرع [ص.3–4].

**5.2 جاكوبي المسار الكامل = حاصل ضرب على كل رأس** [GRIS ص.14]: مكلف حسابياً ومصدر تباين عددي (numerical variance) عندما يقترب المنتج من الصفر/اللانهاية.

**5.3 غموض معايير إعادة الربط للمواد المركّبة** [GRIS ص.15]: «اختبار قابلية الربط يتحقق من خشونة `x_i, x_{i+1}, y_i` ينشأ غموض في مادة ذات طبقة منتشرة (diffuse) وطبقة لامعة (top coat)... كيفية تصنيف خشونة المواد المركّبة بمُعامل واحد؟». الحل تاريخياً: **تفصيص المسار بالفصوص (lobe-indexing)** [GRIS §7.6؛ motiv أساس «ReSTIR PT Enhanced» 2026].

**5.4 ضوضاء انفرادية قرب حواف الهندسة** [GRIS ص.15]: «تظهر مثل هذه الانفراديات أيضاً عند إعادة ربط رؤوس متجاورة، فتزيد الضوضاء قرب حواف الهندسة».

**5.5 تراكم الارتباط الزماني دون سقف ثقة** [«ReSTIR PT Enhanced» ص.3]: «الثقة الزمانية `c_temp` تُقَيَّد بسقف `c_cap` (ثقة جديدة = `min(c_cap, c_temp) + 1`) لتجنّب سلوك بطيء في تجديد العينات وتراكم غير محدود للارتباط».

**5.6 لا خرائط تحويل حجمية (volumetric shift maps)** [GRIS ص.14–15]: دعم كامل لوسائط مُنتقّبة يتطلب خرائط تحويل حجمية سريعة — بقيت عملاً مستقبلي في 2022، وعالجها لاحقاً Volumetric ReSTIR (2021) و Ghost ReSTIR (2026).

**5.7 ReSTIR PT يفترض وجود أسلوب DI ويتخطى مسارات DI** [«ReSTIR PT Enhanced» ص.4] ⇒ تكوين هجين حتمي مع مُخزِّن إضاءة مباشرة.

**5.8 معاملتُه في Primary Sample Space (PSS)**: «تُبنى المسارات من متتاليات `û`؛ التكامل على مكعب وحدة `F(û) = ωₜ(x̃) f̂(x̃)/pₜ(x̃)`» — هشاشات يجب معالجتها عند تغيير التوزيعات [«ReSTIR PT Enhanced» ص.4؛ «التكميلي»: lobe-indexed paths + PSS].

**5.9 المسارات الصعبة (SDS/caustics، سلاسل مرآتية، أبعاد عالية)**: لا يوجد توجيه (guiding) مدمج ⇒ تباين مرتفع — تعالجها ReSTIR PG (2025)، SMS/PSMS-ReSTIR (2025)، ReSTIR BDPT (2025).

**5.10 فشل إعادة الاستخدام الزماني تحت ظروف الحركة/الضبابية الحركية** — Reservoir Splatting (SIGGRAPH 2025).

**5.11 تفكيك/إعادة الظهور (disocclusion)** — Multi-Layer Reservoir Splatting (SIGGRAPH 2026).

**5.12 اختيار الجيران الضعيف** — Compatibility-Guided Neighbor Selection (Junkins et al. 2026): تبديل التباين–الارتباط (bias-vs-correlation tradeoff) في اختيار الجيران.

**5.13 مستويات التفصيل (LoD) الديناميكية** — ReSTIR LoD (SIGGRAPH 2026).

---

## 6. جدول المقارنة الرأسي لنقاط الضعف

| # | المحور | ReSTIR GI (2021) | ReSTIR PT (2022) |
|---|--------|------------------|------------------|
| 1 | نوع المُقدّر | متحيز عملياً في التكرار المكاني/الزماني (مع نسخة غير متحيزة باختبار رؤية) | غير متحيز ببناء (GRIS + arbitrary shift maps) |
| 2 | مصدر التباين الرئيسي | تحيز تغيّر الرؤية + اقتفار العينات الشاشية | تكلفة المسار الأساسي + جاكوبي كامل + حدّ قابلية الربط |
| 3 | نقاط الضعف القاتلة | مصدر خارج الشاشة/مِرآوي/كاميرا سريعة؛ multi-bounce لامع | جلود مركّبة غامضة المعايير؛ انفرادية الحواف؛ لا وسائط حجمية |
| 4 | حلقة فقدان الطاقة | تجاهل `J` (شكل 7) | إعادة الربط الجزئي/الـ replay |
| 5 | الارتباط | مخرجات مترابطة تخالف SVGF | `c_cap` يقيّد تراكم الارتباط الزماني |
| 6 | دالة الهدف | قياسية (للمعان) ⇒ ضوضاء لونية | دالة كاملة على المسار (vector-valued) |
| 7 | المِساحة | screen-space reservoirs | path space كامل `Σ_d ∫_{Ω_d}∫_{Ω_d} ω_n f̂` |
| 8 | ضعف 2024–2026 المعالج | MCMC/RGB ReSTIR/STCV/Blue-noise (ارتباط ولون)، World-space، Pairwise-MIS-stochastic | PT Enhanced (كلفة وفصوص)، Reservoir Splatting، PG/SMS/BDPT (مسارات صعبة)، LoD/Multi-layer/Ghost |

---

## 7. معالجات 2024–2026 لكل ثغرة (أوراق + مستودعات فعلية)

### 7.1 تُعالج نقاط ضعف ReSTIR GI

| الورقة | السنة/الملتقى | الثغرة المعالجة | المعالجة ونتيجتها | المصدر في ZRC |
|---|---|---|---|---|
| Decorrelating ReSTIR Samplers via MCMC Mutations (Sawhney et al.) | 2024 (TOG/arXiv 2211.00166) | العينات المترابطة + استنفاد الخزان (impoverishment) | طفرات MCMC متداخلة مع إعادة العينة المخزنية، مع: «detailed balance لضمان تقدير غير متحيز» وعدم حدوث نفس التحيز عند تكرار الفحص | `arxiv:2211.00166` |
| RGB ReSTIR: Decorrelating Spatiotemporal Importance Resampling with Per-Channel Reservoirs (Mäkitalo et al., GRAPP 2026) | 2026 | الضوضاء اللونية (هدف قياسي) | خزان لكل قناة RGB بدلاً من خزان للمعان | `pdf:rgb-restir-2026-83106b85`, `pdf:rgb-restir-grivapp2026-preprint-76c48ccc`, `web:vga-group-c8c778bc` |
| Spatio-Temporal Control Variates with ReSTIR — ReSTCV (Shi et al., SIGGRAPH 2026, Technical Paper Honorable Mention) | 2026 | ضوضاء اللون + دالة هدف قياسية + تباين المُقدّر | دمج STCV مع ReSTIR كمُتحكّم متغيّر (control variate): «تنتج ReSTCV صوراً أنظف بألوان ثابتة... أول تطبيق عملي لـ STCV» | `pdf:restcv-2026-c11336e3`, `repo:restcv` (GitHub Hercier/ReSTCV), `web:github-hercier-restcv-siggraph-2026-spatio-tempo-c72b92f4` |
| Stochastic Pairwise MIS for Unbiased Large-Kernel Reuse (Hedstrom, Kettunen, Lin, Wyman, Li) | 2026 (EG 2026 / CGF 45(2), DOI 10.1111/cgf.70391) | جيران قليلون لا يحتوون عينات مساهمة؛ تكلفة `O(M²)` | وزن MIS احتمالي قياسي (stochastic resampling MIS) فوق GRIS: «اختيار غير متحيز من عينات الجيران ذات المساهمة العالية»، اختيار مدخلات قائم على العينات دون تحيز | `pdf:stochastic-pairwise-mis-2026-f94ba31a`, `pdf:stochastic-pairwise-mis-eg2026-f94ba31a` |
| Compatibility-Guided Neighbor Selection for ReSTIR (Junkins et al., PACMCGIT 9(4) Art.52, DOI 10.1145/3820024) | 2026 | اختيار جيران ضعيف؛ مبادلة التباين–الارتباط | (1) إرشادية توافق هندسي عملية (2) اختيار جيران مكاني محسّن متوافق مع ReSTIR DI/GI/PT (3) تفكيك مقايضة التحيّز/الارتباط وإعدادات جديدة موصى بها | `pdf:junkins2026compatibility-d5507c5a`, `web:compatibility-guided-neighbor-selection-for-rest-f3923c73` |
| Enhancing Spatiotemporal Resampling with a Novel MIS Weight (Pan et al., CGF 2024, DOI 10.1111/cgf.15049) | 2024 | نمو التباين في نطاق المرشح؛ فقدان الطاقة في ReSTIR DI المتحيز | وزن MIS جديد يمزج عينات من نطاقات مختلفة ويضمن التقارب | `note:paper-59d1e444-enhancing-spatiotemporal-resampli-7340933e` |
| World-Space Spatiotemporal Path Resampling for Path Tracing (Zhang & Wang, CGF 42(7) / PG 2023, DOI 10.1111/cgf.14974) | 2023 | اقتصار ReSTIR GI على screen-space | شبكة تجزئة في فضاء العالم تخزّن مسارات فرعية قابلة لإعادة الاستخدام | `pdf:paper-restirgi-380303c2` |
| World-Space Direct and Indirect Lighting Sample Reuse with Persistent Reservoirs (Yuan et al., PG 2025) | 2025 | اعتماد screen-space ⇒ فشل إعادة الاستخدام | بنية مكانية هجينة + خزانات مستمرة مفهرسة في فضاء العالم؛ RelMSE و MSE أدنى من المكاني-الفحسب | `pdf:content-833eed39` |
| Blue Noise Dithering for Reservoir-Based Spatio-Temporal Importance Resampling (TVCG 2026) | 2026 | الارتباط الزماني/المكاني (banding/streaks) | تردّد أزرق (blue-noise) لتوزيع الخزانات وتفكيك الارتباط البصري | `web:csdl-ieee-computer-society-e3123016` (أُضيف هذا الاستقصاء) |
| ReSTIR FG (Kern et al., EGSR 2024) + Guided ReSTIR FG+ (EGSR 2026) | 2024/2026 | ضوضاء انفصال الشاشة؛ مشاهد كبيرة بأضواء كثيفة | اعادة تجميع فوتونات مخزنية؛ توجيه فوتوني للمشاهد الكبيرة | `pdf:restir-fg-real-time-reservoir-resampled-photon-f-cbf7d57c`, `pdf:guided-restir-fg-photon-resampling-for-large-sce-2ff39a55` |

### 7.2 تُعالج نقاط ضعف ReSTIR PT

| الورقة | السنة | الثغرة المعالجة | المعالجة ونتيجتها | المصدر في ZRC |
|---|---|---|---|---|
| ReSTIR PT Enhanced (Lin, Kettunen, Wyman — PACMCGIT 9(1) Art.13, DOI 10.1145/3804494) | 2026 | كلفة الأساس؛ معايير الربط؛ الترابط الزماني؛ متانة PSS | مسارات مفهرسة بالفصوص (lobe-indexed) + PSS؛ جيران متبادلون يخفضون الكلفة المكانية إلى النصف؛ معايير ربط مستقلة عن المشهد؛ `c_cap` تكيفي؛ «2–3× أسرع وتقليل الخطأ البصري والعددي» | `pdf:restir-pt-enhanced-2026-7af70f6c` |
| Area ReSTIR (Zhang, Lin, Kettunen, Yuksel et al., SIGGRAPH 2024) | 2024 | عمق الحقل/الأطراف؛ كلفة اختبارات الرؤية | توسيع التكامل لبُعد فتحة العدسة: تقدير غير متحيز بعيّنة واحدة لكل بكسل؛ تحسين مسار تتبع الأشعة (« shifting always requires more visibility tests for correct MIS weights... Area ReSTIR يقللها») | `pdf:area-restir-2024-f204154c`, `web:reservoir-splatting-for-temporal-path-resampling-53364c97` |
| Reservoir Splatting for Temporal Path Resampling and Motion Blur (Liu, Lin, Kettunen, Wyman, Ramamoorthi — SIGGRAPH 2025) | 2025 | فشل التكرار الزماني تحت الحركة/الضبابية | خزانات تمثّل مساهمات على امتداد الزمن؛ splatting للخزانات | `web:reservoir-splatting-for-temporal-path-resampling-0021b1e6` (أُضيف)، + الجلسة الأصلية `web:...-53364c97`، repo `reservoir-splatting` |
| Multi-Layer Reservoir Splatting (SIGGRAPH 2026) | 2026 | ضوضاء انفصال (disocclusion) | طبقات متعددة في فضاء الشاشة: «تقليل كبير لضوضاء الانفصال بكلفة إضافية صغيرة» | `pdf:multilayer-splatting-2026-253f2e13`, `pdf:multilayer-reservoir-splatting-sig26-2a915867`, `web:multi-layer-reservoir-splatting-for-temporal-reu-cb6fa743` |
| ReSTIR PG: Path Guiding with Spatiotemporally Resampled Paths (Zeng, Kettunen, Wyman, Wu, Ramamoorthi, Yan, Lin — SIGGRAPH Asia 2025) | 2025 | تباين المسارات الصعبة الوصول (caustics/SDS) | بناء توزيعات توجيه من مخرجات ReSTIR المُعادة عيناتها | `pdf:restir-pg-2025-bda13004`, `pdf:restir-pg-siga25-878f3e90` |
| SMS-ReSTIR / PSMS-ReSTIR (Hong, Duan, Wang, Yuksel, Zeltner, Lin — SIGGRAPH Asia 2025, DOI 10.1145/3757377.3763927) | 2025 | الكاوستيك: «أكثر فعالية من ReSTIR PT الذي يعيد استخدام المسار لأنه لا يستطيع أخذ SDS بعين الاعتبار» | تقسيم فضاء العيّنات + GRIS لاستغلال التماسك الزمكاني لحلول SMS | `pdf:sms-restir-siga25-a99f8569`, `pdf:psms-restir-2025-1f6e82df` |
| ReSTIR BDPT (Hedstrom, Kettunen, Lin et al. — SIGGRAPH 2025) | 2025 | حدود التوجيه الأحادي؛ أوزان MIS المزدوجة المتكررة | دمج BDPT مع ReSTIR؛ أوزان MIS تكرارية سريعة؛ عرض توضيحي مع الكاوستيك | `pdf:restir-bdpt-2025-eff6f643` |
| Gradient-Domain ReSTIR Path Tracing (Wang, Kettunen et al. — EG 2026 / CGF 45(2)) | 2026 | تباين التدرّج/الإزاحة البكسلية | الدمج بين مجال التدرّجات و ReSTIR (كانا «orthogonal largely») | `pdf:gradient-restir-2026-c72aaa7a`, repo `gradient-restir` |
| Real-Time Level-of-Detail Rendering with ReSTIR (Wang, Kettunen, Lin, Wyman, Wu — SIGGRAPH 2026) | 2026 | هندسة LoD الديناميكية | ReSTIR PT على أشكال LoD متغيرة بالمقارنة في زمن متساوٍ | `pdf:wang2026levelofdetail-228e5724`, `pdf:restir-lod-sig26-228e5724`, `web:real-time-level-of-detail-rendering-with-restir--a006745e` |
| Ghost ReSTIR: Volumetric Resampling with Ghost Vertices in Null-Scattering Space (Zhang, Lin, Hong — SIGGRAPH 2026 Poster) | 2026 | الوسائط الحجمية (تعذّر خرائط التحويل الحجمية السريعة في 2022) | رؤوس «شبح» في فضاء التبعثر المعدوم (null-scattering): «تحسين جودة إعادة العينة و حتى 30% أسرع من ReSTIR الحجمي السابق دون ضبط mipmap» | `pdf:ghost-restir-siggraph2026-poster-e0b9dc97` |
| Many-Light Rendering Using ReSTIR-Sampled Shadow Maps (Lin, Wyman — CGF 2025) | 2025 | ظلال الأضواء الكثيرة | خزانات إضاءة مباشرة للمعارف المولّدة بـ ReSTIR | `web:many-light-rendering-using-restir-sampled-shadow-f42da6cf` |
| A Gentle Introduction to ReSTIR: Path Reuse in Real-Time (Wyman, Kettunen, Lin, Bitterli, Yuksel, Jarosz, Kozlowski, De Francesco — SIGGRAPH 2023 Courses) | 2023 | غياب مرجع موحّد لأوزان MIS/التحيز | 61 صفحة تشرح pairwise MIS الدفاعي والتحيز والارتباط وأثر `O(M²)` | `pdf:2023restir-course-notes-10ff8a6c` (أُضيف هذا الاستقصاء) |
| NVIDIA RTXDI (إنتاجي) | — | تبني الطرق في محركات حقيقية | تنفيذ ReSTIR GI/PT في RTXDI (Falcor/UE) | `web:github-nvidia-rtx-rtxdi-github-d44f3cf0` |
| تنفيذ ReSTIR PT الأصلية (DQLin/ReSTIR_PT عبر Falcor) | — | خط أساس قابل للإعادة | كود مصدر SIGGRAPH 2022؛ يُبنى عليه ReSTCV/gradient-restir | `repo:restcv` (+ `repos\restcv`)، `note:repo-b2a9c27f-pkonecki-restir` |
| ToF ReSTIR: Time-of-Flight Rendering with Spatio-temporal Reservoir Resampling (arXiv 2605.11536) | 2026 | تمديد جديد: نقل الزمن | إطار إعادة استخداممكاني-زماني للنقل الزمني للضوء | `arxiv:2605.11536` (أُضيف هذا الاستقصاء) |

---

## 8. المصادر الفعلية وروابطها

### 8.1 محلية (كانت مفهرسة في ZRC قبل هذا الاستقصاء)
- **Ouyang, Liu, Kettunen, Pharr, Pantaleoni 2021.** *ReSTIR GI: Path Resampling for Real-Time Path Tracing.* CGF 40(8). DOI: 10.1111/cgf.14378 — `pdf:restir-gi-2021-52a748cb`
- **Lin, Kettunen, Bitterli, Pantaleoni, Yuksel, Wyman 2022.** *Generalized Resampled Importance Sampling: Foundations of ReSTIR* (+ ReSTIR PT). ACM TOG 41(4) Art.75. DOI: 10.1145/3528223.3530158 — `pdf:gris-restir-pt-2022-38b86bff`
- **Kettunen, Lin, Ramamoorthi 2023.** *Conditional Resampled Importance Sampling and ReSTIR.* SIGGRAPH Asia. DOI: 10.1145/3610548.3618245 — `pdf:conditional-ris-2023-7c39a32f`
- **Sawhney et al. 2024.** *Decorrelating ReSTIR Samplers via MCMC Mutations.* arXiv:2211.00166 — `arxiv:2211.00166`
- **Zhang, Lin, Kettunen, Yuksel et al. 2024.** *Area ReSTIR.* SIGGRAPH 2024 — `pdf:area-restir-2024-f204154c`
- **Zhang & Wang 2023.** *World-Space Spatiotemporal Path Resampling.* CGF 42(7). DOI: 10.1111/cgf.14974 — `pdf:paper-restirgi-380303c2`
- **Yuan et al. 2025.** *World-Space Direct and Indirect Lighting Sample Reuse with Persistent Reservoirs.* PG 2025 — `pdf:content-833eed39`
- **Zeng et al. 2025.** *ReSTIR PG.* SIGGRAPH Asia 2025 — `pdf:restir-pg-2025-bda13004` / `pdf:restir-pg-siga25-878f3e90`
- **Hedstrom et al. 2025.** *ReSTIR BDPT.* SIGGRAPH 2025 — `pdf:restir-bdpt-2025-eff6f643`
- **Hong et al. 2025.** *SMS/PSMS-ReSTIR.* SIGGRAPH Asia 2025. DOI: 10.1145/3757377.3763927 — `pdf:sms-restir-siga25-a99f8569`, `pdf:psms-restir-2025-1f6e82df`
- **Lin, Kettunen, Wyman 2026.** *ReSTIR PT Enhanced.* PACMCGIT 9(1) Art.13. DOI: 10.1145/3804494 — `pdf:restir-pt-enhanced-2026-7af70f6c`
- **Shi, Wu, Wu, Xu 2026.** *ReSTCV.* SIGGRAPH 2026. DOI: 10.1145/3799902.3811113 — `pdf:restcv-2026-c11336e3` + `repo:restcv` (GitHub: Hercier/ReSTCV)
- **Hedstrom et al. 2026.** *Stochastic Pairwise MIS for Unbiased Large-Kernel Reuse in Real-Time.* EG 2026 / CGF 45(2). DOI: 10.1111/cgf.70391 — `pdf:stochastic-pairwise-mis-2026-f94ba31a`
- **Junkins et al. 2026.** *Compatibility-Guided Neighbor Selection for ReSTIR.* PACMCGIT 9(4) Art.52. DOI: 10.1145/3820024 — `pdf:junkins2026compatibility-d5507c5a`
- **Wang et al. 2026.** *Gradient-Domain ReSTIR Path Tracing.* EG 2026 — `pdf:gradient-restir-2026-c72aaa7a`
- **Multi-Layer Reservoir Splatting 2026** / **ReSTIR LoD 2026** (SIGGRAPH 2026) — `pdf:multilayer-splatting-2026-253f2e13`, `pdf:wang2026levelofdetail-228e5724`, `pdf:restir-lod-sig26-228e5724`
- **Ghost ReSTIR** (SIGGRAPH 2026 Poster) — `pdf:ghost-restir-siggraph2026-poster-e0b9dc97`
- **RGB ReSTIR** (Mäkitalo et al., GRAPP 2026) — `pdf:rgb-restir-2026-83106b85`, `pdf:rgb-restir-grivapp2026-preprint-76c48ccc`
- **ReSTIR FG** (EGSR 2024) / **Guided ReSTIR FG+** (EGSR 2026) — `pdf:restir-fg-real-time-reservoir-resampled-photon-f-cbf7d57c`, `pdf:guided-restir-fg-photon-resampling-for-large-sce-2ff39a55`
- **Pan et al. 2024.** *Enhancing Spatiotemporal Resampling with a Novel MIS Weight.* CGF. DOI: 10.1111/cgf.15049 — `note:paper-59d1e444-enhancing-spatiotemporal-resampli-7340933e`
- صفحات NVIDIA Research المرصوفة والمستودعات المحلية: `web:github-nvidia-rtx-rtxdi-github-d44f3cf0` (RTXDI)، `web:github-thelogarhythm-awesome-restir-a-curated-li-ca78af2b` (قائمة مراجع شاملة)، `web:compatibility-guided-neighbor-selection-for-rest-f3923c73`، `web:multi-layer-reservoir-splatting-for-temporal-reu-cb6fa743`، `web:real-time-level-of-detail-rendering-with-restir--a006745e`، `web:many-light-rendering-using-restir-sampled-shadow-f42da6cf`، `web:reservoir-splatting-for-temporal-path-resampling-53364c97`، ومستودعات `.zrc/blobs/repos/`: `restcv`, `gradient-restir`, `reservoir-splatting`، وملاحظات تنفيذية: `note:repo-b3ebff65-shallairo-restir-gi` (UE5.8/Lumen)، `note:repo-bdf1fbf3-yuphin-lumen` (Vulkan Lumen)، `note:repo-461f6288-cybrdelic-webgpu-restir-demo`، `note:repo-937d9315-ml200-royaltracer-dx`، `note:repo-b2a9c27f-pkonecki-restir`، `note:repo-6fe9725a-thelogarhythm-awesome-restir-a-curat`.

### 8.2 أُضيفت حديثاً إلى ZRC عبر `zrc ingest` خلال هذا الاستقصاء فقط
| المصدر | source_id الجديد | الرابط |
|---|---|---|
| A Gentle Introduction to ReSTIR — Course Notes (SIGGRAPH 2023 Courses، 61 صفحة، PDF) | `pdf:2023restir-course-notes-10ff8a6c` | https://intro-to-restir.cwyman.org/presentations/2023ReSTIR_Course_Notes.pdf |
| Wyman & Panteleev, *Rearchitecting Spatiotemporal Resampling for Production* (HPG 2021، DOI 10.2312/hpg.20211281) | `web:rearchitecting-spatiotemporal-resampling-for-pro-8d7c8fd1` | https://research.nvidia.com/labs/rtr/publication/wyman2021rearchitecting/ |
| Liu et al., *Reservoir Splatting* (SIGGRAPH 2025) — صفحة المشروع | `web:reservoir-splatting-for-temporal-path-resampling-0021b1e6` | https://research.nvidia.com/labs/rtr/publication/liu2025splatting |
| ToF ReSTIR (2026، arXiv، LaTeX خام) | `arxiv:2605.11536` | https://arxiv.org/abs/2605.11536 |
| Blue Noise Dithering for Reservoir-Based Spatio-Temporal Importance Resampling (TVCG 2026) | `web:csdl-ieee-computer-society-e3123016` | https://www.computer.org/csdl/journal/tg/2026/10/11589466/2hLQIlCzLQ4 |

---

## 9. سجل التحقق البصري (`zrc zoom`) — ما رُئي فعلاً قبل كتابة المعادلات

| المصدر | الصفحات المُكَبَّرة | ما تحقّق منه |
|---|---|---|
| `pdf:gris-restir-pt-2022-38b86bff` | 5, 6, 7, 8, 14, 15 | تعميم RIS، التعريف 4.1 (UCW)، معادلة الوزن 6، المعادلة 9، التعريف 4.2 (shift mapping + Jacobian)، التصحيح الدفاعي 13–15، المقدر 11–12، الدفاعي 21، الوزن المبسّط 22، التعريف 5.1، النظرية 4.3.1 والمعادلتان 29–30، §8.1 جاكوبي المسار الكامل ومعايير فصوص BSDF، §7.6 lobe-indexed paths، PSS، صعوبة الوسائط الحجمية |
| `pdf:restir-gi-2021-52a748cb` | 5, 6 (صفحة كاملة + 4 تقريبات bbox)، 7, 10 | الهدف `p̂ = L_o(x_s, −ω_o)` (معادلة 10)، جاكوبي المعادلة 11 بكامل رموزها العلوية، الشكل 7 (أثر الجاكوبي)، §4.3 التحيز + الخوارزمية 4 السطر 18 (اختبار الرؤية) والتشابه الهندسي 25°، الشكلان 9 و10، §6 القيود (كاميرا سريعة، مِرآوي، multi-bounce لامع، المخرجات المترابطة وSVGF) |
| `pdf:restir-pt-enhanced-2026-7af70f6c` | 3, 4 | معادلة الوزن 1، معادلة جاكوبي التحويل الهجين 2، `c_cap`/الثقة الزمانية، وصف الـ hybrid shift، إعادة حساب رأس الربط، lobe-indexed + PSS، فرض وجود DI |
| `pdf:stochastic-pairwise-mis-2026-f94ba31a` | 4 | الأوزان العامة الدفاعية 11a/11b، الوزن المُعدّل 14 (مع الجاكوبي)، إسقاط العينات خارج النطاق إلى صفر |
| `pdf:2023restir-course-notes-10ff8a6c` | 46, 47 | Pairwise MIS: 7.3، التخفيض القياسي 7.4، proxy 7.5، الدفاعي 7.6، التعميم بالثقة 7.7/7.8، Tip 7.1/7.2، تفسير أثر `O(M²)` |
| `pdf:conditional-ris-2023-7c39a32f` | 2, 3, 4 | تعريف UCW 3.1، تعريف UCW الشرطي 4.1 (معادلة 5)، ضبط Joint UCW (6–7، نظرية 4.1)، المعادلات 9، 12، 13 |
| `pdf:junkins2026compatibility-d5507c5a` | 2 | المساهمات الثلاثة، صياغة مقايضة التحيّز/الارتباط |

جميع الصور المُكَدَّسة (WebP) متاحة في `.zrc/blobs/zoom_cache/`.

---

## 10. الخلاصة

- **ReSTIR GI** يخسر في **التحيز والارتباط وحدود فضاء الشاشة**: تحيز مرئية في الظلال والأسطح اللامعة، فشل مع المِرآوي والكاميرا السريعة والـ multi-bounce اللامع، ومخرجات مترابطة تخالف مرشّحات مثل SVGF — وكلها مُبرَّنة داخل الورقة الأصلية نفسها.
- **ReSTIR PT** يخسر في **الكلفة والتفردية (singularity) وحدود قابلية الربط**: تكلفة المسار الأساسي وجاكوبيه الكامل، غموض معايير الربط للمواد المركّبة، ضوضاء الحواف، تراكم ارتباط زماني يحتاج `c_cap`، وغياب خرائط التحويل الحجمية.
- **رياضيّاً:** نقطة الالتقاء هي UCW (تعريف GRIS)؛ وزن إعادة العينة `w_i = m_i p̂ W_{X_i} |∂T_i/∂X_i|` ووزن المساهمة `W_Y = 1/p̂(Y) Σ w_j` هما العمود الفقري المشترك؛ الفرق الجوهري أن ReSTIR GI يستعمل «قيمة هدف» قياسية + تكرار متحيز عملياً، بينما ReSTIR PT يطبّق تحويلات كاملة على مساحة المسار بأوزان MIS مُعمَّمة (pairwise defensive) وبجاكوبي كامل على كل رأس.
- **تناقص العائد** حقيقة نظرية مُثبتة في GRIS: لا يتحقق تباين صفري بعيّنة واحدة إلا إذا `p̂ ∝ f`؛ لذلك تُفسَّر كل محاولات 2024–2026 (إرشاد، ألوان، نوى كبيرة، اختيار جيران، تحكّم متغيّر) بأنها محاولات لجعل `p̂` أقرب إلى `f`.