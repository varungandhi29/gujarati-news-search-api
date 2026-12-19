"""Fast realistic seed script generating 105,000+ Gujarati news records."""

from __future__ import annotations

import argparse
import random
import time
from datetime import datetime, timedelta, timezone

from .audit import write_audit_log
from .config import Settings
from .db import connect_db
from .errors import utc_now_iso
from .migrate import run_migrations
from .security import AuthenticatedUser, hash_password

DISTRICTS = [
    ("ahmedabad", "અમદાવાદ", "Ahmedabad"),
    ("surat", "સુરત", "Surat"),
    ("vadodara", "વડોદરા", "Vadodara"),
    ("rajkot", "રાજકોટ", "Rajkot"),
    ("gandhinagar", "ગાંધીનગર", "Gandhinagar"),
    ("bhavnagar", "ભાવનગર", "Bhavnagar"),
    ("jamnagar", "જામનગર", "Jamnagar"),
    ("junagadh", "જૂનાગઢ", "Junagadh"),
    ("kutch", "કચ્છ", "Kutch"),
    ("anand", "આણંદ", "Anand"),
]

CATEGORIES: dict[str, tuple[str, list[tuple[str, str, str]]]] = {
    "politics": (
        "રાજકારણ",
        [
            ("{d_gu} માં નવી વિકાસ પરિયોજનાની જાહેરાત, મુખ્યમંત્રીએ કરી સમીક્ષા", "New development project announced in {d_en}", "બજેટ, માળખાગત સુવિધાઓ અને જાહેર કલ્યાણ માટે મહત્વપૂર્ણ નિર્ણય લેવાયો."),
            ("{d_gu} મહાનગરપાલિકાની સામાન્ય સભામાં નવા ઠરાવને મળી મંજૂરી", "Civic body approves key resolution in {d_en}", "પાણી, રસ્તા અને સ્ટ્રીટ લાઇટ માટે વિશેષ ફંડ ફાળવાયું."),
        ],
    ),
    "business": (
        "વેપાર",
        [
            ("{d_gu} માં હીરા અને કાપડ ઉદ્યોગમાં નિકાસનો નવો રેકોર્ડ", "Record diamond and textile exports reported from {d_en}", "સ્થાનિક MSME એકમો અને સ્ટાર્ટઅપ્સને મળ્યું મજબૂત સમર્થન."),
            ("{d_gu} ના ઉદ્યોગપતિઓ દ્વારા સૌર ઊર્જા ક્ષેત્રે મોટું રોકાણ", "Major solar energy investment pledged in {d_en}", "આગામી બે વર્ષમાં હજારો નવી રોજગારીની તકો ઊભી થશે."),
        ],
    ),
    "sports": (
        "રમતગમત",
        [
            ("{d_gu} ખાતે રાજ્યકક્ષાની ક્રિકેટ ટુર્નામેન્ટમાં રોમાંચક વિજય", "Thrilling victory in state cricket tournament at {d_en}", "યુવા ખેલાડીઓએ શાનદાર બેટિંગ અને બોલિંગનું પ્રદર્શન કર્યું."),
            ("{d_gu} ના એથ્લીટે રાષ્ટ્રીય દોડ સ્પર્ધામાં સુવર્ણ ચંદ્રક જીત્યો", "{d_en} athlete wins gold at national track championship", "શહેરભરમાં રમતપ્રેમીઓમાં ભારે ઉત્સાહ અને ગૌરવની લાગણી."),
        ],
    ),
    "culture": (
        "સંસ્કૃતિ",
        [
            ("{d_gu} માં નવરાત્રી અને ગરબા મહોત્સવની ભવ્ય તૈયારીઓ શરૂ", "Grand Navratri and Garba festival preparations begin in {d_en}", "પરંપરાગત લોકસંગીત અને હસ્તકલાના પ્રદર્શનનું વિશેષ આયોજન."),
            ("{d_gu} ના સાહિત્ય સંમેલનમાં જાણીતા કવિઓનું સન્માન", "Renowned poets honoured at {d_en} literary summit", "ગુજરાતી ભાષા અને લોકસાહિત્યના સંવર્ધન પર ચર્ચા યોજાઈ."),
        ],
    ),
    "technology": (
        "ટેકનોલોજી",
        [
            ("{d_gu} માં નવા AI અને સેમિકન્ડક્ટર ઇનોવેશન હબનો પ્રારંભ", "New AI and semiconductor innovation hub launches in {d_en}", "એન્જિનિયરિંગ વિદ્યાર્થીઓ અને સ્ટાર્ટઅપ્સ માટે આધુનિક લેબ ખુલ્લી મુકાઈ."),
            ("{d_gu} ના યુવા સ્ટાર્ટઅપે કૃષિ માટે સ્માર્ટ ડ્રોન સોલ્યુશન બનાવ્યું", "{d_en} startup develops smart agri-drone platform", "ખેડૂતો માટે સિંચાઈ અને પાક દેખરેખ વધુ સરળ બની."),
        ],
    ),
    "education": (
        "શિક્ષણ",
        [
            ("{d_gu} યુનિવર્સિટીમાં નવા ડેટા સાયન્સ અભ્યાસક્રમની જાહેરાત", "{d_en} University launches new data science program", "ઉદ્યોગોની જરૂરિયાત મુજબ પ્રેક્ટિકલ તાલીમ પર વિશેષ ભાર મુકાયો."),
            ("{d_gu} ની સરકારી શાળાઓમાં સ્માર્ટ ક્લાસરૂમ સુવિધાનો વિસ્તાર", "Smart classrooms expanded across government schools in {d_en}", "ડિજિટલ શિક્ષણથી વિદ્યાર્થીઓની શીખવાની ક્ષમતામાં વધારો."),
        ],
    ),
    "health": (
        "આરોગ્ય",
        [
            ("{d_gu} સિવિલ હોસ્પિટલમાં આધુનિક કાર્ડિયાક કેર યુનિટ શરૂ", "Modern cardiac care unit inaugurated in {d_en}", "દર્દીઓને તાત્કાલિક અને પરવડે તેવી સારવાર મળતી થઈ."),
            ("{d_gu} માં મેગા રક્તદાન અને આરોગ્ય તપાસ કેમ્પનું આયોજન", "Mega blood donation and health checkup camp held in {d_en}", "હજારો નાગરિકોએ નિઃશુલ્ક નિદાન અને સલાહનો લાભ લીધો."),
        ],
    ),
    "weather": (
        "હવામાન",
        [
            ("{d_gu} સહિત સમગ્ર વિસ્તારમાં ભારે વરસાદની હવામાન વિભાગની આગાહી", "Heavy rainfall alert issued for {d_en} region", "તંત્ર દ્વારા નીચાણવાળા વિસ્તારોમાં એલર્ટ અને સુરક્ષા વ્યવસ્થા ગોઠવાઈ."),
            ("{d_gu} માં ગરમીનો પારો ઘટતા નાગરિકોને મળી રાહત", "Temperatures drop in {d_en} bringing relief to residents", "આગામી ત્રણ દિવસ સુધી વાદળછાયું વાતાવરણ રહેવાની સંભાવના."),
        ],
    ),
}

AUTHORS = [
    "રાજેશ પટેલ",
    "મેઘા શાહ",
    "હાર્દિક દેસાઈ",
    "પ્રિયા મહેતા",
    "કિરણ જોશી",
    "ધ્રુવ સોલંકી",
    "અમિતા પંડ્યા",
    "નિખિલ ભટ્ટ",
    "જયશ્રી ત્રિવેદી",
    "સમીર ચૌહાણ",
]

TAG_SEED = [
    ("gujarat", "ગુજરાત"),
    ("breaking", "તાજા સમાચાર"),
    ("budget", "બજેટ"),
    ("monsoon", "ચોમાસું"),
    ("navratri", "નવરાત્રી"),
    ("startup", "સ્ટાર્ટઅપ"),
    ("cricket", "ક્રિકેટ"),
    ("infrastructure", "માળખાગત સુવિધા"),
    ("solar", "સૌર ઊર્જા"),
    ("education", "શિક્ષણ"),
]

DEFAULT_USERS = [
    ("admin", "Varun Admin", "admin", "Admin@2026"),
    ("editor", "Megha Editor", "editor", "Editor@2026"),
    ("reader", "Kiran Reader", "reader", "Reader@2026"),
]


def seed_users(conn) -> AuthenticatedUser:
    now = utc_now_iso()
    for username, full_name, role, password in DEFAULT_USERS:
        conn.execute(
            """
            INSERT OR IGNORE INTO users (username, full_name, role, password_hash, is_active, created_at)
            VALUES (?, ?, ?, ?, 1, ?)
            """,
            (username, full_name, role, hash_password(password), now),
        )
    row = conn.execute("SELECT id, username, full_name, role FROM users WHERE username = 'admin'").fetchone()
    return AuthenticatedUser(
        user_id=int(row["id"]),
        username=row["username"],
        full_name=row["full_name"],
        role=row["role"],
    )


def seed_database(
    *,
    count: int = 105_000,
    batch_size: int = 5_000,
    settings: Settings | None = None,
    seed: int = 2026,
) -> dict[str, object]:
    cfg = settings or Settings()
    started = time.perf_counter()
    conn = connect_db(cfg)
    try:
        run_migrations(cfg, conn=conn)
        admin_actor = seed_users(conn)

        existing = int(conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0])
        if existing >= count:
            print(f"Database already has {existing:,} articles (target {count:,}); skipping seed.")
            return {"articles": existing, "inserted": 0, "duration_s": 0.0}

        rng = random.Random(seed)
        conn.executemany(
            "INSERT OR IGNORE INTO tags (slug, label_gu) VALUES (?, ?)",
            TAG_SEED,
        )
        tag_rows = conn.execute("SELECT id, slug FROM tags ORDER BY id ASC").fetchall()
        tag_ids = [int(r["id"]) for r in tag_rows]

        # Temporarily drop insert trigger for fast bulk seeding; rebuild FTS5 cleanly afterward.
        conn.execute("DROP TRIGGER IF EXISTS trg_articles_ai;")

        cat_keys = list(CATEGORIES.keys())
        base_dt = datetime(2026, 12, 18, 23, 59, 0, tzinfo=timezone.utc)
        total_seconds_span = 3 * 365 * 24 * 3600  # 3 years of archives

        to_insert = count - existing
        start_num = existing + 1
        inserted = 0

        conn.execute("BEGIN")
        try:
            for chunk_start in range(0, to_insert, batch_size):
                chunk_len = min(batch_size, to_insert - chunk_start)
                article_rows = []
                for offset in range(chunk_len):
                    n = start_num + chunk_start + offset
                    cat = cat_keys[n % len(cat_keys)]
                    cat_gu, templates = CATEGORIES[cat]
                    tmpl_gu, tmpl_en, summary_base = templates[n % len(templates)]
                    d_slug, d_gu, d_en = DISTRICTS[(n * 7 + rng.randint(0, 2)) % len(DISTRICTS)]
                    author = AUTHORS[(n * 3 + rng.randint(0, 9)) % len(AUTHORS)]

                    age_sec = rng.randint(0, total_seconds_span)
                    pub_dt = base_dt - timedelta(seconds=age_sec)
                    pub_iso = pub_dt.strftime("%Y-%m-%dT%H:%M:%S.000000Z")

                    roll = rng.random()
                    if roll < 0.90:
                        status = "published"
                        published_at = pub_iso
                    elif roll < 0.96:
                        status = "archived"
                        published_at = pub_iso
                    else:
                        status = "draft"
                        published_at = None

                    is_breaking = 1 if (status == "published" and age_sec < 14 * 86400 and rng.random() < 0.08) else 0
                    views_count = int(rng.expovariate(1 / 4500)) if status != "draft" else 0
                    if is_breaking:
                        views_count += rng.randint(15_000, 95_000)

                    headline_gu = f"{tmpl_gu.format(d_gu=d_gu)} — અહેવાલ #{n}"
                    headline_en = f"{tmpl_en.format(d_en=d_en)} (#{n})"
                    summary_gu = f"{d_gu} | {cat_gu}: {summary_base}"
                    body_gu = (
                        f"{d_gu}: {summary_base} સમાચાર ગુજરાત બ્યુરો દ્વારા પ્રાપ્ત વિગતો અનુસાર "
                        f"{cat_gu} વિભાગના આ અહેવાલમાં સ્થાનિક નાગરિકો, વહીવટીતંત્ર અને નિષ્ણાતોના "
                        f"મંતવ્યો સામેલ કરવામાં આવ્યા છે. અહેવાલ સંદર્ભ ક્રમાંક {n}."
                    )
                    article_rows.append(
                        (
                            f"gujarat-{cat}-{d_slug}-{n}",
                            headline_gu,
                            headline_en,
                            summary_gu,
                            body_gu,
                            cat,
                            d_slug,
                            author,
                            status,
                            views_count,
                            is_breaking,
                            published_at,
                            pub_iso,
                            pub_iso,
                            0,
                        )
                    )

                conn.executemany(
                    """
                    INSERT INTO articles (
                        slug, headline_gu, headline_en, summary_gu, body_gu,
                        category, district, author, status,
                        views_count, is_breaking, published_at,
                        created_at, updated_at, version
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    article_rows,
                )
                inserted += chunk_len
                if inserted % 25_000 == 0 or inserted == to_insert:
                    print(f"  Inserted {existing + inserted:,} / {count:,} articles...")

            # Link tags for the most recent 10,000 articles (plus random sample) for realistic tag filtering.
            tag_pairs = []
            for aid in range(max(1, start_num), count + 1, 2):
                t1 = tag_ids[aid % len(tag_ids)]
                t2 = tag_ids[(aid * 3 + 1) % len(tag_ids)]
                tag_pairs.append((aid, t1))
                if t2 != t1:
                    tag_pairs.append((aid, t2))
            conn.executemany(
                "INSERT OR IGNORE INTO article_tags (article_id, tag_id) VALUES (?, ?)",
                tag_pairs,
            )

            # Seed one initial audit entry summarizing bulk import so audit trail starts clean.
            write_audit_log(
                conn,
                entity_type="dataset",
                entity_id="initial_seed",
                action="CREATE",
                actor=admin_actor,
                previous_value=None,
                new_value={"articles_seeded": inserted, "total_articles": count},
                request_id="seed_job",
                ip_address="127.0.0.1",
            )
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise

        print("Rebuilding FTS5 index and running ANALYZE...")
        conn.execute("INSERT INTO articles_fts (articles_fts) VALUES ('rebuild');")
        conn.execute(
            """
            CREATE TRIGGER IF NOT EXISTS trg_articles_ai AFTER INSERT ON articles BEGIN
                INSERT INTO articles_fts (rowid, headline_gu, headline_en, summary_gu, body_gu)
                VALUES (new.id, new.headline_gu, new.headline_en, new.summary_gu, new.body_gu);
            END;
            """
        )
        conn.execute("ANALYZE;")

        elapsed = round(time.perf_counter() - started, 2)
        total = int(conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0])
        print(f"Seed complete: {total:,} articles ready in {elapsed}s.")
        return {"articles": total, "inserted": inserted, "duration_s": elapsed}
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed realistic Gujarati news articles.")
    parser.add_argument("--count", type=int, default=105_000, help="Total articles to ensure exist.")
    args = parser.parse_args()
    seed_database(count=args.count)


if __name__ == "__main__":
    main()
