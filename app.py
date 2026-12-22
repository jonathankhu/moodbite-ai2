
import base64
import html
import json
import mimetypes
import re
from pathlib import Path
from urllib.parse import urlencode, quote
from urllib.request import Request, urlopen

import streamlit as st
from google import genai
from google.genai import types

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / 'assets'
DB = ROOT / 'foods.json'

st.set_page_config(
    page_title='MoodBite AI | Your Mood, Your Food',
    page_icon='🌿',
    layout='wide',
    initial_sidebar_state='collapsed'
)

# ---------- SAGE GREEN DESIGN ----------

st.markdown('''
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700;800&display=swap');

.stApp {
    background:linear-gradient(145deg,#F8F7F0,#EEF3E9 70%,#FAF5E9);
    color:#233D2B;
}
html,body,[data-testid="stApp"] {
    font-family:'DM Sans',sans-serif;
}
.block-container {
    max-width:1200px;
    padding-top:2rem;
}
h1,h2,h3 {
    color:#233D2B !important;
}
.stButton>button,.stDownloadButton>button {
    border-radius:14px;
    font-weight:700;
}
.stButton>button[kind="primary"] {
    background:#426B50;
    color:white;
    border:0;
}
.stButton>button[kind="primary"]:hover {
    background:#31533E;
    color:white;
}
[data-testid="stMetric"] {
    background:white;
    padding:16px;
    border:1px solid #DCE6D9;
    border-radius:16px;
}
[data-testid="stExpander"] {
    border:1px solid #B8CDB6;
    border-radius:16px;
    background:#FFFFFF;
}
.hero {
    display:flex;
    align-items:center;
    gap:28px;
    background:linear-gradient(120deg,#31533E,#719578);
    border-radius:28px;
    padding:clamp(22px,4vw,48px);
    margin:12px 0 24px;
    color:white;
}
.hero h1 {
    color:white !important;
    font-size:clamp(2rem,4vw,3.5rem);
    line-height:1.1;
    margin:12px 0;
}
.hero p {
    color:#F4F7EF;
    line-height:1.6;
}
.hero img {
    width:100%;
    aspect-ratio:1/1;
    object-fit:cover;
    border-radius:20px;
}
.eyebrow {
    color:#E0EBD9;
    font-weight:700;
    letter-spacing:2px;
    font-size:12px;
}
.food-card {
    background:white;
    border:1px solid #DDE7D9;
    border-radius:22px;
    padding:16px;
    box-shadow:0 8px 24px #31533E12;
    margin-bottom:12px;
}
.food-card img,.food-placeholder {
    width:100%;
    height:176px;
    object-fit:cover;
    border-radius:14px;
    margin-bottom:12px;
}
.food-placeholder {
    display:grid;
    place-items:center;
    background:#E4EDE0;
    font-size:64px;
}
.food-card h3 {
    font-size:20px;
    margin:4px 0 8px;
}
.food-price {
    font-size:22px;
    color:#426B50;
    font-weight:800;
}
.tag {
    display:inline-block;
    background:#E4EDE0;
    color:#31533E;
    padding:6px 10px;
    border-radius:999px;
    font-size:12px;
    font-weight:700;
    margin:4px 5px 4px 0;
}
.small-muted {
    color:#647765;
    font-size:13px;
    line-height:1.5;
}
.footer {
    text-align:center;
    color:#647765;
    padding:36px 0 12px;
}
@media(max-width:600px) {
    .hero {flex-wrap:wrap;}
    .hero>div {min-width:100%;}
    .hero img {max-height:180px;}
}
</style>
''', unsafe_allow_html=True)

# ---------- FOOD DATABASE ----------

MOODS = ['Happy','Sad','Stressed','Bored','Tired']
HUNGERS = ['A little hungry','Moderately hungry','Very hungry']
SPICY = ['No preference','Yes','No']


def seed(name, price, spicy, size, emoji, moods, kcal, image):
    return dict(
        name=name,
        price=price,
        spicy=spicy,
        size=size,
        emoji=emoji,
        moods=moods,
        calories=list(kcal),
        image=image,
        source='Original'
    )


SEEDS = [
    seed('Spicy Ramen',150,True,3,'🍜',
         ['Stressed','Tired'],(550,750),'spicy_ramen.jpg'),

    seed('Beef Noodles',140,True,3,'🥩',
         ['Stressed','Sad'],(500,700),'beef noodle.jpg'),

    seed('Chicken Rice',100,False,2,'🍚',
         ['Happy','Tired'],(550,700),'chicken-rice2.jpg'),

    seed('Dumplings',80,False,1,'🥟',
         ['Happy','Bored'],(250,400),'dumpling.webp'),

    seed('Fried Rice',90,False,2,'🍳',
         ['Happy','Bored'],(550,750),'EggFriedRice4.jpg'),

    seed('Hot Pot',220,True,3,'🍲',
         ['Sad','Stressed'],(600,900),'images-7.jpeg'),

    seed('Sushi Set',180,False,2,'🍣',
         ['Happy','Bored'],(350,550),'sushi.jpeg'),

    seed('Curry Rice',130,True,3,'🍛',
         ['Tired','Sad'],(650,900),'curry rice.jpeg'),

    seed('Sandwich',75,False,1,'🥪',
         ['Happy','Tired'],(300,450),'sandwhich.jpg'),

    seed('Pasta',160,False,2,'🍝',
         ['Bored','Sad'],(500,750),'pasta.jpeg'),
]


def identity(name):
    return re.sub(r'[^\w]+','',name.casefold())


def validate_food(raw):
    if not isinstance(raw,dict):
        return None

    try:
        name = raw['name'].strip()
        price = raw['price']
        size = raw['size']
        spicy = raw['spicy']
        lo, hi = raw['calories']
        moods = raw['moods']

        if not 2 <= len(name) <= 70 or not identity(name):
            return None

        if type(price) is not int or not 1 <= price <= 5000:
            return None

        if type(size) is not int or size not in (1,2,3):
            return None

        if type(spicy) is not bool:
            return None

        if type(lo) is not int or type(hi) is not int:
            return None

        if not 10 <= lo <= hi <= 3000:
            return None

        if not isinstance(moods,list) or not moods:
            return None

        if any(m not in MOODS for m in moods):
            return None

        emoji = raw.get('emoji','🍽️')

        if not isinstance(emoji,str) or len(emoji)>12:
            emoji = '🍽️'

        return dict(
            name=name,
            price=price,
            spicy=spicy,
            size=size,
            emoji=emoji,
            moods=list(dict.fromkeys(moods)),
            calories=[lo,hi],
            source='AI estimate'
        )

    except (KeyError,TypeError,ValueError,AttributeError):
        return None


# ---------- AUTOMATIC FOOD MEMORY ----------

def read_saved():
    try:
        raw = json.loads(
            DB.read_text(encoding='utf-8')
        ) if DB.exists() else []

        if not isinstance(raw,list):
            return []

        return [
            f for item in raw
            if (f := validate_food(item)) is not None
        ]

    except (OSError,ValueError):
        return []


def merge_foods(*groups):
    result = {}

    for group in groups:
        for f in group:
            result.setdefault(identity(f['name']),f)

    return list(result.values())


def all_foods():
    return merge_foods(SEEDS,read_saved())


def save_new(new):
    existing = all_foods()
    known = {identity(f['name']) for f in existing}
    fresh = []

    for raw in new:
        f = validate_food(raw)

        if f and identity(f['name']) not in known:
            fresh.append(f)
            known.add(identity(f['name']))

    if fresh:
        data = merge_foods(read_saved(),fresh)
        tmp = DB.with_suffix('.tmp')

        tmp.write_text(
            json.dumps(data,ensure_ascii=False,indent=2),
            encoding='utf-8'
        )

        tmp.replace(DB)

    return fresh


# ---------- GEMINI CONNECTION ----------

@st.cache_resource(show_spinner=False)
def ai_client():
    key = st.secrets['GEMINI_API_KEY']
    return genai.Client(api_key=key)


@st.cache_data(ttl=3600,show_spinner=False)
def model_name():
    configured = st.secrets.get('GEMINI_MODEL','')

    if configured:
        return configured

    models = []

    for m in ai_client().models.list():
        name = (m.name or '').split('/')[-1]
        actions = m.supported_actions or []

        if (
            name.startswith('gemini-')
            and 'generateContent' in actions
            and 'flash' in name
            and not any(
                x in name for x in (
                    'image','audio','tts','live',
                    'embedding','preview','experimental','-exp'
                )
            )
        ):
            models.append(name)

    for preferred in (
        'gemini-3.8-flash-lite',
        'gemini-3.1-flash-lite',
        'gemini-2.5-flash-lite',
        'gemini-3.8-flash',
        'gemini-2.5-flash'
    ):
        if preferred in models:
            return preferred

    if not models:
        raise RuntimeError('No suitable text model')

    return sorted(models,reverse=True)[0]


# ---------- AI FOOD GENERATOR ----------
import time

def generate_with_retry(model, contents, config):
    client = ai_client()
    last_error = None

    # Retry the main model
    for attempt in range(2):
        try:
            return client.models.generate_content(
                model=model,
                contents=contents,
                config=config
            )
        except Exception as e:
            last_error = e
            code = getattr(e, "code", None)

            if code not in (404, 429, 500, 502, 503, 504):
                raise

            if code == 404:
                break

            if attempt == 0:
                time.sleep(2)

    # Find alternative Gemini models
    alternatives = []

    for item in client.models.list():
        name = (item.name or "").split("/")[-1]
        actions = item.supported_actions or []

        if (
            name != model
            and name.startswith("gemini-")
            and "flash" in name
            and "generateContent" in actions
            and not any(x in name for x in [
                "image", "audio", "tts",
                "live", "embedding", "preview", "-exp"
            ])
        ):
            alternatives.append(name)

    alternatives.sort(
        key=lambda name: "lite" not in name
    )

    # Try up to two alternative models
    for alternative in alternatives[:2]:
        try:
            print("Trying model:", alternative)

            return client.models.generate_content(
                model=alternative,
                contents=contents,
                config=config
            )

        except Exception as e:
            last_error = e
            print("Model failed:", getattr(e, "code", None))

            if getattr(e, "code", None) not in (
                404, 429, 500, 502, 503, 504
            ):
                raise

            time.sleep(2)

    raise last_error
FOOD_SCHEMA = {
    'type':'array',
    'items':{
        'type':'object',
        'properties':{
            'name':{'type':'string'},
            'price':{'type':'integer'},
            'spicy':{'type':'boolean'},
            'size':{'type':'integer'},
            'emoji':{'type':'string'},
            'moods':{
                'type':'array',
                'items':{'type':'string'}
            },
            'calories':{
                'type':'array',
                'items':{'type':'integer'}
            }
        },
        'required':[
            'name','price','spicy','size',
            'emoji','moods','calories'
        ]
    }
}


def generate_foods(context,budget,spicy='No preference'):

    existing = all_foods()

    prompt = f'''
    Suggest 3 distinct real dishes commonly available
    in Taiwan, suitable for a student.

    Context: {context}

    Maximum estimated price per dish: NT${budget}.
    Spicy preference: {spicy}.

    If Yes, only spicy.
    If No, only non-spicy.

    Do not duplicate these names or obvious synonyms:
    {', '.join(f['name'] for f in existing)}.

    Use English food names.
    Use whole TWD per serving.
    Give approximate calorie range per serving.

    Size:
    1 = snack
    2 = regular
    3 = large

    Include one food emoji.
    Moods must be selected from {MOODS}.

    Moods are subjective preferences, not medical claims.
    Return only structured data.
    '''

    response = generate_with_retry(
        model=model_name(),
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type='application/json',
            response_json_schema=FOOD_SCHEMA
        )
    )

    raw = json.loads(response.text)

    if not isinstance(raw,list):
        raise ValueError('Invalid response')

    clean = [
        f for item in raw
        if (f := validate_food(item))
        and f['price'] <= budget
        and (
            spicy == 'No preference'
            or f['spicy'] == (spicy == 'Yes')
        )
    ]

    return save_new(clean[:8])


def show_ai_error(exc):

    code = getattr(exc,'code',None)

    hint = {
        400:'Check the selected model and API configuration.',
        401:'Check your API key.',
        403:'Check API permissions or project access.',
        404:'The selected model may be unavailable.',
        429:'API quota or rate limit reached. Try again later.',
        503:'Gemini is temporarily unavailable.'
    }.get(
        code,
        'Check internet, API key, model access and quota.'
    )

    st.warning(
        f'AI request failed. {hint} '
        'Your saved food recommendations are still available.'
    )


def expand_foods(context,budget,spicy='No preference'):

    try:
        with st.spinner('Gemini is discovering new dishes...'):
            fresh = generate_foods(context,budget,spicy)

        if fresh:
            st.success(
                f'{len(fresh)} new dishes added '
                'to your saved food library.'
            )
        else:
            st.success(
                'No new valid dishes found. '
                'Using the saved library.'
            )

    except Exception as exc:
        show_ai_error(exc)


# ---------- RECOMMENDATION ALGORITHM ----------

def calculate_score(food,mood,budget,hunger,spicy):

    if food['price'] > budget:
        return None

    if spicy != 'No preference':
        if food['spicy'] != (spicy == 'Yes'):
            return None

    score = 40 + 30 * (mood in food['moods']) + 10

    gap = abs(
        food['size'] - (HUNGERS.index(hunger)+1)
    )

    return min(
        100,
        score + (20 if gap == 0 else 10 if gap == 1 else 0)
    )


def ranked_foods(mood,budget,hunger,spicy):

    items = [
        (f,s) for f in all_foods()
        if (
            s := calculate_score(
                f,mood,budget,hunger,spicy
            )
        ) is not None
    ]

    return sorted(
        items,
        key=lambda x:(-x[1],x[0]['price'])
    )


# ---------- AUTOMATIC FOOD IMAGES ----------

def local_image(filename):

    if not filename:
        return None

    path = ASSETS / filename

    if not path.is_file():
        return None

    mime = mimetypes.guess_type(path.name)[0] or 'image/jpeg'

    return (
        f'data:{mime};base64,'
        + base64.b64encode(path.read_bytes()).decode('ascii')
    )


@st.cache_data(ttl=300,show_spinner=False)
def commons_image_legacy(name):

    params = dict(
        action='query',
        generator='search',
        gsrsearch=f'{name} food filetype:bitmap',
        gsrnamespace=6,
        gsrlimit=5,
        prop='imageinfo',
        iiprop='url|extmetadata',
        iiurlwidth=500,
        format='json'
    )

    try:
        req = Request(
            'https://commons.wikimedia.org/w/api.php?'
            + urlencode(params),
            headers={
                'User-Agent':
                'MoodBiteStudentPrototype/3.0 (educational Streamlit app)'
            }
        )

        with urlopen(req,timeout=10) as res:
            data = json.load(res)

        pages = sorted(
            data.get('query',{}).get('pages',{}).values(),
            key=lambda p:p.get('index',99)
        )

        for p in pages:

            info = p.get('imageinfo',[{}])[0]
            url = info.get('thumburl','')

            if not url.startswith('https://upload.wikimedia.org/'):
                continue

            meta = info.get('extmetadata',{})

            license_name = meta.get(
                'LicenseShortName',{}
            ).get('value','')

            if not license_name.startswith(
                ('CC BY','CC0','Public domain')
            ):
                continue

            artist = re.sub(
                '<[^>]+>','',
                meta.get('Artist',{}).get('value','')
            )[:150]

            source = (
                'https://commons.wikimedia.org/wiki/'
                + quote(p['title'].replace(' ','_'),safe=':')
            )

            return url,source,artist,license_name

    except Exception as e:
        print("Commons image lookup:", type(e).__name__, getattr(e, "code", ""))

    return None


@st.cache_data(ttl=600, show_spinner=False)
def commons_image(name):

    params = urlencode({
        "q": name,
        "page_size": 8,
        "license": "by,by-sa,cc0,pdm"
    })

    headers = {
        "User-Agent": "MoodBite/3.1 (student food app)",
        "Accept": "application/json"
    }

    try:

        req = Request(
            "https://api.openverse.org/v1/images/?" + params,
            headers=headers
        )

        with urlopen(req, timeout=10) as res:
            data = json.load(res)

        for item in data.get("results", []):

            if item.get("license") not in (
                "by", "by-sa", "cc0", "pdm"
            ):
                continue

            if item.get("mature") or item.get("category") not in (
                None, "", "photograph"
            ):
                continue

            source = item.get("foreign_landing_url") or ""
            thumb = item.get("thumbnail") or ""

            if not source.startswith("https://") or not thumb.startswith("https://api.openverse.org/"):
                continue

            try:
                req = Request(
                    thumb,
                    headers={"User-Agent": headers["User-Agent"]}
                )

                with urlopen(req, timeout=8) as res:
                    mime = res.headers.get_content_type()
                    blob = res.read(3_000_001)

                if mime not in (
                    "image/jpeg",
                    "image/png",
                    "image/webp"
                ) or not 0 < len(blob) <= 3_000_000:
                    continue

            except Exception:
                continue

            title = item.get("title") or name

            artist = f'{title} — {item.get("creator") or "Unknown creator"}'

            license_name = (
                item["license"].upper() + " " +
                (item.get("license_version") or "")
            ).strip()

            license_url = item.get("license_url") or ""

            if license_url.startswith("https://creativecommons.org/"):
                license_name += " · " + license_url

            src = (
                "data:" + mime + ";base64," +
                base64.b64encode(blob).decode("ascii")
            )

            return src, source, artist, license_name

    except Exception as e:
        print(
            "Openverse image lookup:",
            type(e).__name__,
            getattr(e, "code", "")
        )

    return commons_image_legacy(name)



# ---------- PREMIUM FOOD CARDS ----------

def food_card(food,score=None,description='',online_images=False):

    esc = html.escape
    src = local_image(food.get('image'))
    credit = ''

    if not src and online_images:

        found = commons_image(food['name'])

        if found:
            src,source,artist,license_name = found

            credit = f'''
            <div class="small-muted">
                Illustrative photo:
                <a href="{esc(source,quote=True)}"
                target="_blank" rel="noopener noreferrer">
                Wikimedia Commons</a>
                · {esc(artist)} · {esc(license_name)}
            </div>
            '''
            credit = '<details style="margin-top:8px;font-size:11px;color:#647765"><summary style="cursor:pointer">Photo credit</summary>' + credit + "</details>"

    if src:
        visual = f'''
        <img src="{esc(src,quote=True)}"
        alt="{esc(food['name'],quote=True)}">
        '''
    else:
        visual = f'''
        <div class="food-placeholder">
        {esc(food['emoji'])}
        </div>
        '''

    match = (
        f'<span class="tag">{score:.0f}% Match</span>'
        if score is not None else ''
    )

    lo,hi = food['calories']

    st.html(f'''
    <div class="food-card">
        {visual}
        <h3>{esc(food['name'])}</h3>
        <div class="food-price">~ NT${food['price']}</div>

        <div class="small-muted">
            Estimated {lo}–{hi} kcal per serving
        </div>

        <span class="tag">
            {'🌶️ Spicy' if food['spicy'] else 'Non-spicy'}
        </span>

        {match}

        <span class="tag">{esc(food['source'])}</span>

        <p class="small-muted">{esc(description)}</p>

        {credit}
    </div>
    ''')


    # MOODBITE_LOCATION_V1
    from urllib.parse import urlencode

    names = {
        "Braised Pork Rice": "滷肉飯",
        "Minced Pork Rice": "肉燥飯",
        "Oyster Vermicelli": "蚵仔麵線",
        "Chicken Rice": "雞肉飯",
        "Beef Noodles": "牛肉麵",
        "Fried Rice": "炒飯",
        "Dumplings": "水餃"
    }

    area = st.session_state.get(
        "restaurant_area", ""
    ).strip()

    dish = names.get(
        food["name"], food["name"]
    )

    query = f"{dish} {area or 'near me'}"

    maps_url = (
        "https://www.google.com/maps/search/?"
        + urlencode({
            "api": 1,
            "query": query
        })
    )

    st.link_button(
        "📍 Find Nearby Restaurants",
        maps_url
    )



# ---------- APPLICATION HEADER ----------

left,right = st.columns([3,1])

left.markdown('### 🌿 MoodBite **AI**')
right.caption('Smart Food Decision Platform')

hero = local_image('spicy_ramen.jpg')

hero_visual = (
    f'<div style="flex:0 1 265px"><img src="{hero}" alt="Ramen"></div>'
    if hero else ''
)

st.html(f'''
<div class="hero">
    <div style="flex:1">
        <div class="eyebrow">
            YOUR PERSONAL FOOD COMPANION
        </div>

        <h1>Your Mood.<br>Your Food. 🍃</h1>

        <p>
            Less deciding, more enjoying.<br>
            Discover food that matches your mood,
            budget and lifestyle.
        </p>
    </div>
    {hero_visual}
</div>
''')

# ---------- NAVIGATION ----------

PAGES = [
    '🍽️ Discover Food',
    '💰 Budget Planner',
    '👥 Group Decision',
    '✨ Ask AI'
]

page = st.segmented_control(
    'Explore MoodBite',
    PAGES,
    default=PAGES[0],
    selection_mode='single',
    label_visibility='collapsed',
    width='stretch'
) or PAGES[0]

st.caption(
    f'Food library: {len(all_foods())} dishes · '
    'Prices and calories are estimates, '
    'not verified restaurant data.'
)

with st.expander('AI & image settings',expanded=False):

    ai_enabled = st.checkbox(
        'Generate new dishes with Gemini',
        value=True,
        key='ai_expand'
    )

    online_images = st.checkbox(
        'Find food photos automatically (Openverse / Wikimedia)',
        value=True,
        key='online_images'
    )

    st.caption(
        'AI uses your Google API quota and sends selected '
        'preferences to Google. Online images send dish names '
        'to Wikimedia. Neither is required for the original features.'
    )


st.text_input(
    "📍 Your location (optional)",
    placeholder="Hualien, Taichung, or your university",
    key="restaurant_area"
)

st.caption(
    "Leave blank to search near you in Google Maps."
)

st.divider()


# ==========================================
# PAGE 1 — DISCOVER FOOD
# ==========================================

if page == PAGES[0]:

    st.header('What are you craving today?')
    st.write('Tell us how you feel. We’ll find your match.')

    c1,c2 = st.columns(2)

    with c1:

        mood = st.pills(
            '😊 Mood',
            MOODS,
            default='Happy',
            selection_mode='single'
        ) or 'Happy'

        hunger = st.selectbox(
            '🍴 Hunger level',
            HUNGERS,
            index=1
        )

    with c2:

        budget = st.slider(
            '💰 Budget (NT$)',
            50,500,150
        )

        spicy = st.selectbox(
            '🌶️ Spicy preference',
            SPICY
        )

    sig = (mood,budget,hunger,spicy)

    if st.button(
        '✨ Find My Perfect Food',
        type='primary',
        use_container_width=True
    ):

        if ai_enabled:
            expand_foods(
                f'Mood {mood}; hunger {hunger}',
                budget,
                spicy
            )

        st.session_state['discover_v3'] = (
            sig,
            ranked_foods(*sig)
        )

    saved = st.session_state.get('discover_v3')

    if saved and saved[0] == sig:

        results = saved[1]

        if results:

            st.subheader('Handpicked for you')
            cols = st.columns(3)

            for i,(f,s) in enumerate(results[:6]):

                with cols[i%3]:
                    food_card(
                        f,s,
                        'Matched to your preferences',
                        online_images
                    )

        else:
            st.warning(
                'No match. Try changing your preferences or budget.'
            )


# ==========================================
# PAGE 2 — BUDGET PLANNER
# ==========================================

elif page == PAGES[1]:

    st.header('Smart Student Budget Planner')
    st.write('Two different meals. One smart budget.')

    budget = st.slider(
        'Daily food budget (NT$)',
        100,800,300
    )

    c1,c2 = st.columns(2)

    mood = c1.selectbox(
        'Mood',MOODS,
        key='plan_mood_v3'
    )

    hunger = c2.selectbox(
        'Hunger',HUNGERS,
        index=1,
        key='plan_hunger_v3'
    )

    spicy = st.selectbox(
        'Spicy preference',
        SPICY,
        key='plan_spicy_v3'
    )

    sig = (budget,mood,hunger,spicy)

    if st.button(
        '✨ Build My Meal Plan',
        type='primary',
        use_container_width=True
    ):

        if ai_enabled:
            expand_foods(
                f'Two student meals for {mood}, {hunger}, '
                f'combined budget NT${budget}',
                budget,
                spicy
            )

        ranked = ranked_foods(
            mood,budget,hunger,spicy
        )

        options = []

        for i,(a,sa) in enumerate(ranked):

            for b,sb in ranked[i+1:]:

                total = a['price'] + b['price']

                if total <= budget:
                    options.append(
                        ((sa+sb)/2,total,a,b)
                    )

        st.session_state['plan_v3'] = (
            sig,
            max(options,key=lambda x:(x[0],-x[1]))
            if options else None
        )

    saved = st.session_state.get('plan_v3')

    if saved and saved[0] == sig:

        best = saved[1]

        if best is None:

            st.warning(
                'No two different meals fit this budget and preference.'
            )

        else:

            score,total,lunch,dinner = best

            for col,label,f in zip(
                st.columns(2),
                ['☀️ Lunch','🌙 Dinner'],
                [lunch,dinner]
            ):

                with col:
                    st.markdown(f'#### {label}')
                    food_card(
                        f,
                        online_images=online_images
                    )

            a,b,c,d = st.columns(4)

            a.metric(
                'Estimated spend',
                f'NT${total}'
            )

            b.metric(
                'Remaining',
                f'NT${budget-total}'
            )

            c.metric(
                'Match score',
                f'{score:.0f}%'
            )

            lo = lunch['calories'][0] + dinner['calories'][0]
            hi = lunch['calories'][1] + dinner['calories'][1]

            d.metric(
                'Meal calories',
                f'{lo}–{hi} kcal'
            )

            st.progress(
                total/budget,
                text=f'NT${total} out of NT${budget}'
            )

            st.caption(
                'Two meals only; this is not a full-day nutrition plan.'
            )


# ==========================================
# PAGE 3 — GROUP DECISION
# ==========================================

elif page == PAGES[2]:

    st.header('Better Together')
    st.write(
        'Different moods. Different budgets. One shared food choice.'
    )

    count = st.slider(
        'Number of friends',2,5,2
    )

    people = []

    for i in range(count):

        with st.expander(
            f'Friend {i+1}',
            expanded=True
        ):

            a,b = st.columns(2)

            m = a.selectbox(
                'Mood',
                MOODS,
                key=f'm3_{i}'
            )

            h = a.selectbox(
                'Hunger',
                HUNGERS,
                key=f'h3_{i}'
            )

            budget = b.slider(
                'Budget (NT$)',
                50,500,150,
                key=f'b3_{i}'
            )

            spicy = b.selectbox(
                'Spicy preference',
                SPICY,
                key=f's3_{i}'
            )

            people.append((m,budget,h,spicy))

    sig = tuple(people)

    if st.button(
        '🤝 Find Our Food',
        type='primary',
        use_container_width=True
    ):

        prefs = {
            p[3] for p in people
        } - {'No preference'}

        if len(prefs)>1:

            st.info(
                'Spicy preferences conflict. Choose No preference '
                'for one friend to allow a shared dish.'
            )

        elif ai_enabled:

            expand_foods(
                f'Group preferences: {people}',
                min(p[1] for p in people),
                next(iter(prefs),'No preference')
            )

        results = []

        for f in all_foods():

            scores = [
                calculate_score(f,*p)
                for p in people
            ]

            if all(s is not None for s in scores):

                results.append(
                    (f,min(scores),sum(scores)/len(scores))
                )

        results.sort(
            key=lambda x:(-x[1],-x[2],x[0]['price'])
        )

        st.session_state['group_v3'] = (
            sig,results
        )

    saved = st.session_state.get('group_v3')

    if saved and saved[0] == sig:

        results = saved[1]

        if not results:

            st.warning(
                'No shared match. Try adjusting budgets or spicy preferences.'
            )

        else:

            st.success('Your group matches are ready!')

            for col,(f,low,avg) in zip(
                st.columns(3),
                results[:3]
            ):

                with col:

                    if (low,avg) == results[0][1:]:
                        st.caption('🏆 Top group match')

                    food_card(
                        f,
                        avg,
                        f'Lowest individual match: {low:.0f}%',
                        online_images
                    )


# ==========================================
# PAGE 4 — GEMINI AI CHATBOT
# ==========================================

else:

    st.header('✨ Ask MoodBite AI')

    st.write(
        'Tell me your mood, budget, cravings '
        'or food preferences in your own words.'
    )

    st.caption(
        'Messages are sent to Gemini. Avoid sharing '
        'private information. Recommendations and nutrition '
        'estimates are not medical advice.'
    )

    messages = st.session_state.setdefault(
        'chat_v3',[]
    )

    if st.button(
        'Clear chat',
        key='clear_chat_v3'
    ):

        messages.clear()
        st.rerun()

    if not messages:

        with st.chat_message('assistant'):

            st.write(
                'Hi! 🌿 I’m your food companion. '
                'What are you craving today?'
            )

    for msg in messages:

        with st.chat_message(msg['role']):
            st.markdown(msg['content'])

    if prompt := st.chat_input(
        'I am tired and have NT$150...'
    ):

        messages.append({
            'role':'user',
            'content':prompt
        })

        with st.chat_message('user'):
            st.write(prompt)

        with st.chat_message('assistant'):

            try:

                with st.spinner(
                    'Finding something delicious...'
                ):

                    history = [
                        types.Content(
                            role=(
                                'user' if m['role']=='user'
                                else 'model'
                            ),
                            parts=[
                                types.Part.from_text(
                                    text=m['content']
                                )
                            ]
                        )
                        for m in messages[-12:]
                    ]

                    library = [
                        {
                            k:f[k] for k in (
                                'name','price','spicy','calories'
                            )
                        }
                        for f in all_foods()[:60]
                    ]

                    system = '''
                    You are MoodBite, a friendly Taiwan
                    student food assistant.

                    Reply in the user's language.

                    Detect stated mood and food preferences
                    without medical diagnosis.

                    Suggest real dishes, including foods
                    beyond the saved library.

                    Prices in NTD and calories are estimates,
                    not live restaurant data.

                    Respect budget and dietary preferences.

                    Show arithmetic for estimated totals.

                    Ask users to confirm allergens with sellers.

                    Never claim current stock or verified
                    restaurant prices.

                    Keep answers concise.
                    '''

                    system += (
                        ' Saved library examples: '
                        + json.dumps(library,ensure_ascii=False)
                    )

                    reply = generate_with_retry(
                        model=model_name(),
                        contents=history,
                        config=types.GenerateContentConfig(
                            system_instruction=system
                        )
                    ).text

                    if not reply:
                        raise ValueError('Empty reply')

                st.markdown(reply)

                messages.append({
                    'role':'assistant',
                    'content':reply
                })

            except Exception as exc:

                show_ai_error(exc)
                messages.pop()


# ---------- FOOTER ----------

st.markdown('''
<div class="footer">
    🌿 <b>MoodBite AI 3.0</b><br>
    Made for students, food lovers &amp; indecisive friends.<br>
    <small>Innovation Project • Prototype Version</small>
</div>
''',unsafe_allow_html=True)
