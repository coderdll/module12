import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

from flask import Flask, g, redirect, render_template, request, url_for


BASE_DIR = Path(__file__).resolve().parent
DATABASE = BASE_DIR / "esep_mvp.db"

STATUS_DRAFT = "Черновик"
STATUS_REVIEW = "На согласовании"
STATUS_REWORK = "Доработка"
STATUS_APPROVED = "Согласовано"
STATUS_PUBLISHED = "Утверждено"

app = Flask(__name__)


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(error):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def ensure_column(db, table_name, column_name, column_sql):
    columns = {
        row["name"]
        for row in db.execute(f"PRAGMA table_info({table_name})").fetchall()
    }
    if column_name not in columns:
        db.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_sql}")


def init_db():
    db = get_db()
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS forms (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            status TEXT NOT NULL,
            version TEXT NOT NULL,
            owner TEXT NOT NULL,
            legal_basis TEXT,
            registration_number TEXT,
            package_code TEXT,
            published_at TEXT
        );

        CREATE TABLE IF NOT EXISTS indicators (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            description TEXT NOT NULL,
            contour TEXT NOT NULL,
            collection_type TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS form_indicators (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            form_id INTEGER NOT NULL,
            indicator_id INTEGER NOT NULL,
            source_contour TEXT,
            collection_type TEXT,
            justification TEXT,
            UNIQUE(form_id, indicator_id),
            FOREIGN KEY (form_id) REFERENCES forms(id),
            FOREIGN KEY (indicator_id) REFERENCES indicators(id)
        );

        CREATE TABLE IF NOT EXISTS source_systems (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            owner TEXT NOT NULL,
            api_endpoint TEXT NOT NULL,
            update_frequency TEXT NOT NULL,
            key_field TEXT NOT NULL,
            status TEXT NOT NULL,
            indicator_catalog TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS approval_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            form_id INTEGER NOT NULL,
            action TEXT NOT NULL,
            actor_role TEXT NOT NULL,
            comment TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (form_id) REFERENCES forms(id)
        );
        """
    )
    ensure_column(db, "forms", "legal_basis", "legal_basis TEXT")
    ensure_column(db, "forms", "registration_number", "registration_number TEXT")
    ensure_column(db, "forms", "package_code", "package_code TEXT")
    ensure_column(db, "forms", "published_at", "published_at TEXT")
    ensure_column(db, "form_indicators", "source_contour", "source_contour TEXT")
    ensure_column(db, "form_indicators", "collection_type", "collection_type TEXT")
    ensure_column(db, "form_indicators", "justification", "justification TEXT")
    db.commit()


def seed_db():
    db = get_db()

    forms_count = db.execute("SELECT COUNT(*) FROM forms").fetchone()[0]
    if forms_count >= 0:
        db.executemany(
            """
            INSERT OR IGNORE INTO forms
            (code, name, status, version, owner, legal_basis, registration_number, package_code, published_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    "AF-001",
                    "Форма по занятости и кадрам",
                    STATUS_DRAFT,
                    "1.0",
                    "БНС РК",
                    "Проект приказа по статистике занятости",
                    None,
                    None,
                    None,
                ),
                (
                    "AF-002",
                    "Форма по демографическим показателям",
                    STATUS_REVIEW,
                    "1.2",
                    "Министерство здравоохранения",
                    "Методика мониторинга демографических показателей",
                    None,
                    None,
                    None,
                ),
                (
                    "AF-003",
                    "Форма по цифровым услугам",
                    STATUS_PUBLISHED,
                    "2.0",
                    "МЦРИАП РК",
                    "Приказ о мониторинге цифровых услуг",
                    "ЭКБ-2026-115",
                    "XML-7B8E12",
                    "2026-04-24",
                ),
            ],
        )

    indicators_count = db.execute("SELECT COUNT(*) FROM indicators").fetchone()[0]
    if indicators_count >= 0:
        db.executemany(
            """
            INSERT OR IGNORE INTO indicators (code, name, description, contour, collection_type)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (
                    "IND-001",
                    "Численность работников",
                    "Показатель для оценки занятости по административным данным.",
                    "K2",
                    "E",
                ),
                (
                    "IND-002",
                    "Количество зарегистрированных организаций",
                    "Может поступать из регистровых источников без ручного ввода.",
                    "K1",
                    "E",
                ),
                (
                    "IND-003",
                    "Оценка качества заполнения формы",
                    "Пока собирается вручную как часть первичного сбора.",
                    "K3",
                    "F",
                ),
                (
                    "IND-004",
                    "Количество оказанных цифровых услуг",
                    "Формируется в ведомственной информационной системе цифровых сервисов.",
                    "K2",
                    "E",
                ),
                (
                    "IND-005",
                    "Количество получателей новой программы",
                    "Новый показатель, который пока отсутствует в цифровых контурах.",
                    "K3",
                    "F",
                ),
            ],
        )

    sources_count = db.execute("SELECT COUNT(*) FROM source_systems").fetchone()[0]
    if sources_count >= 0:
        db.executemany(
            """
            INSERT OR IGNORE INTO source_systems
            (code, name, owner, api_endpoint, update_frequency, key_field, status, indicator_catalog)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    "SRC-K1-SDU",
                    "Smart Data Ukimet",
                    "БНС РК",
                    "https://api.gov/sdu",
                    "ежедневно",
                    "БИН/ИИН",
                    "Активна",
                    "ИИН, БИН, ОКЭД, КАТО, дата регистрации",
                ),
                (
                    "SRC-K2-MOH",
                    "ИС МЗ РК",
                    "Министерство здравоохранения",
                    "https://api.gov/moh",
                    "ежемесячно",
                    "БИН организации",
                    "Паспортизирована",
                    "Медицинский персонал, коечный фонд, загрузка стационаров",
                ),
                (
                    "SRC-K2-DIGITAL",
                    "Платформа цифровых услуг",
                    "МЦРИАП РК",
                    "https://api.gov/digital-services",
                    "еженедельно",
                    "БИН поставщика услуги",
                    "Паспортизирована",
                    "Цифровые услуги, транзакции, SLA, каналы оказания",
                ),
            ],
        )

    forms_by_code = {
        row["code"]: row["id"] for row in db.execute("SELECT id, code FROM forms").fetchall()
    }
    indicators_by_code = {
        row["code"]: row
        for row in db.execute(
            "SELECT id, code, contour, collection_type FROM indicators"
        ).fetchall()
    }
    starter_links = [
        (
            forms_by_code["AF-001"],
            indicators_by_code["IND-001"]["id"],
            indicators_by_code["IND-001"]["contour"],
            indicators_by_code["IND-001"]["collection_type"],
            "",
        ),
        (
            forms_by_code["AF-001"],
            indicators_by_code["IND-002"]["id"],
            indicators_by_code["IND-002"]["contour"],
            indicators_by_code["IND-002"]["collection_type"],
            "",
        ),
        (
            forms_by_code["AF-001"],
            indicators_by_code["IND-003"]["id"],
            indicators_by_code["IND-003"]["contour"],
            indicators_by_code["IND-003"]["collection_type"],
            "",
        ),
        (
            forms_by_code["AF-002"],
            indicators_by_code["IND-002"]["id"],
            indicators_by_code["IND-002"]["contour"],
            indicators_by_code["IND-002"]["collection_type"],
            "",
        ),
        (
            forms_by_code["AF-002"],
            indicators_by_code["IND-003"]["id"],
            indicators_by_code["IND-003"]["contour"],
            indicators_by_code["IND-003"]["collection_type"],
            "",
        ),
        (
            forms_by_code["AF-003"],
            indicators_by_code["IND-002"]["id"],
            indicators_by_code["IND-002"]["contour"],
            indicators_by_code["IND-002"]["collection_type"],
            "",
        ),
        (
            forms_by_code["AF-003"],
            indicators_by_code["IND-004"]["id"],
            indicators_by_code["IND-004"]["contour"],
            indicators_by_code["IND-004"]["collection_type"],
            "",
        ),
    ]
    db.executemany(
        """
        INSERT OR IGNORE INTO form_indicators
        (form_id, indicator_id, source_contour, collection_type, justification)
        VALUES (?, ?, ?, ?, ?)
        """,
        starter_links,
    )

    events_count = db.execute("SELECT COUNT(*) FROM approval_events").fetchone()[0]
    if events_count == 0:
        forms_by_code = {
            row["code"]: row["id"] for row in db.execute("SELECT id, code FROM forms").fetchall()
        }
        db.executemany(
            """
            INSERT INTO approval_events (form_id, action, actor_role, comment, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (
                    forms_by_code["AF-002"],
                    "Отправлена на согласование",
                    "Методолог БНС",
                    "Форма направлена юристу и подписанту",
                    "2026-04-22 10:15",
                ),
                (
                    forms_by_code["AF-003"],
                    "Утверждена и опубликована",
                    "Руководитель-подписант",
                    "Форма синхронизирована с ЕРАФД и ЭКБ",
                    "2026-04-24 09:40",
                ),
            ],
        )

    db.execute(
        """
        UPDATE form_indicators
        SET source_contour = COALESCE(
                NULLIF(source_contour, ''),
                (SELECT contour FROM indicators WHERE indicators.id = form_indicators.indicator_id)
            ),
            collection_type = COALESCE(
                NULLIF(collection_type, ''),
                (SELECT collection_type FROM indicators WHERE indicators.id = form_indicators.indicator_id)
            ),
            justification = COALESCE(justification, '')
        """
    )

    db.execute(
        """
        UPDATE forms
        SET status = ?
        WHERE code = 'AF-003'
          AND (registration_number IS NOT NULL OR package_code IS NOT NULL OR published_at IS NOT NULL)
        """,
        (STATUS_PUBLISHED,),
    )

    db.execute(
        """
        UPDATE forms
        SET status = COALESCE(NULLIF(status, ''), ?),
            registration_number = COALESCE(NULLIF(registration_number, ''), 'ЭКБ-2026-115'),
            package_code = COALESCE(NULLIF(package_code, ''), 'XML-7B8E12'),
            published_at = COALESCE(NULLIF(published_at, ''), '2026-04-24')
        WHERE code = 'AF-003'
        """,
        (STATUS_PUBLISHED,),
    )

    db.execute(
        """
        UPDATE forms
        SET legal_basis = CASE
            WHEN code = 'AF-001' THEN COALESCE(NULLIF(legal_basis, ''), 'Проект приказа по статистике занятости')
            WHEN code = 'AF-002' THEN COALESCE(NULLIF(legal_basis, ''), 'Методика мониторинга демографических показателей')
            WHEN code = 'AF-003' THEN COALESCE(NULLIF(legal_basis, ''), 'Приказ о мониторинге цифровых услуг')
            ELSE legal_basis
        END
        """
    )
    db.commit()


def calculate_overlap_analysis(db, current_form_id):
    current_form = db.execute(
        "SELECT id, code, name, owner FROM forms WHERE id = ?",
        (current_form_id,),
    ).fetchone()
    if current_form is None:
        return []

    current_indicator_ids = {
        row["indicator_id"]
        for row in db.execute(
            "SELECT indicator_id FROM form_indicators WHERE form_id = ?",
            (current_form_id,),
        ).fetchall()
    }

    comparisons = []
    other_forms = db.execute(
        "SELECT id, code, name, owner FROM forms WHERE id != ? ORDER BY id",
        (current_form_id,),
    ).fetchall()

    for other_form in other_forms:
        other_indicator_ids = {
            row["indicator_id"]
            for row in db.execute(
                "SELECT indicator_id FROM form_indicators WHERE form_id = ?",
                (other_form["id"],),
            ).fetchall()
        }

        unique_total = len(current_indicator_ids | other_indicator_ids)
        common_total = len(current_indicator_ids & other_indicator_ids)
        overlap_ratio = (common_total / unique_total) if unique_total else 0
        overlap_percent = round(overlap_ratio * 100, 1)

        if overlap_percent >= 40:
            if current_form["owner"] == other_form["owner"]:
                consolidation_model = "Полное объединение"
            elif common_total == len(current_indicator_ids) or common_total == len(other_indicator_ids):
                consolidation_model = "Перераспределение периодичности"
            else:
                consolidation_model = "Модульная структура"
        else:
            consolidation_model = "Мониторинг без консолидации"

        comparisons.append(
            {
                "form_id": other_form["id"],
                "code": other_form["code"],
                "name": other_form["name"],
                "owner": other_form["owner"],
                "common_total": common_total,
                "unique_total": unique_total,
                "overlap_percent": overlap_percent,
                "requires_consolidation": overlap_percent >= 40,
                "consolidation_model": consolidation_model,
            }
        )

    return sorted(comparisons, key=lambda item: item["overlap_percent"], reverse=True)


def build_erafd_summary(db):
    forms = db.execute(
        """
        SELECT id, code, name, status, version, owner, registration_number, package_code, published_at
        FROM forms
        ORDER BY code
        """
    ).fetchall()

    erafd_forms = []
    for form in forms:
        indicators = db.execute(
            """
            SELECT indicators.code,
                   indicators.name,
                   form_indicators.source_contour,
                   form_indicators.collection_type,
                   form_indicators.justification
            FROM form_indicators
            JOIN indicators ON indicators.id = form_indicators.indicator_id
            WHERE form_indicators.form_id = ?
            ORDER BY indicators.code
            """,
            (form["id"],),
        ).fetchall()

        overlap_analysis = calculate_overlap_analysis(db, form["id"])
        max_overlap = max((item["overlap_percent"] for item in overlap_analysis), default=0)
        erafd_forms.append(
            {
                "id": form["id"],
                "code": form["code"],
                "name": form["name"],
                "status": form["status"],
                "version": form["version"],
                "owner": form["owner"],
                "registration_number": form["registration_number"],
                "package_code": form["package_code"],
                "published_at": form["published_at"],
                "indicators": indicators,
                "indicator_count": len(indicators),
                "max_overlap": max_overlap,
                "requires_review": max_overlap >= 40,
            }
        )

    overlap_matrix = []
    for form in forms:
        for item in calculate_overlap_analysis(db, form["id"]):
            if form["id"] < item["form_id"]:
                overlap_matrix.append(
                    {
                        "left_code": form["code"],
                        "left_name": form["name"],
                        "right_code": item["code"],
                        "right_name": item["name"],
                        "common_total": item["common_total"],
                        "unique_total": item["unique_total"],
                        "overlap_percent": item["overlap_percent"],
                        "requires_consolidation": item["requires_consolidation"],
                        "consolidation_model": item["consolidation_model"],
                    }
                )

    overlap_matrix.sort(key=lambda row: row["overlap_percent"], reverse=True)
    return erafd_forms, overlap_matrix


def evaluate_form_readiness(db, form_id):
    form = db.execute(
        """
        SELECT id, code, name, status, version, owner, legal_basis, registration_number, package_code, published_at
        FROM forms
        WHERE id = ?
        """,
        (form_id,),
    ).fetchone()
    if form is None:
        return None

    indicators = db.execute(
        """
        SELECT form_indicators.id AS link_id,
               indicators.code,
               indicators.name,
               form_indicators.source_contour,
               form_indicators.collection_type,
               form_indicators.justification
        FROM form_indicators
        JOIN indicators ON indicators.id = form_indicators.indicator_id
        WHERE form_indicators.form_id = ?
        ORDER BY indicators.code
        """,
        (form_id,),
    ).fetchall()

    blocking_issues = []
    warning_issues = []
    ready_messages = []

    if len(indicators) == 0:
        blocking_issues.append("В форме нет ни одного показателя.")

    if not form["legal_basis"]:
        blocking_issues.append("Не указано нормативное основание формы.")

    for indicator in indicators:
        if (
            indicator["source_contour"] in {"K1", "K2"}
            and indicator["collection_type"] == "F"
            and not (indicator["justification"] or "").strip()
        ):
            blocking_issues.append(
                f"{indicator['code']}: для K1/K2 с типом F требуется обоснование."
            )

    overlap_analysis = calculate_overlap_analysis(db, form_id)
    for item in overlap_analysis:
        if item["requires_consolidation"]:
            warning_issues.append(
                f"{item['code']}: пересечение {item['overlap_percent']}% — нужен анализ на консолидацию."
            )

    auto_count = sum(
        1
        for indicator in indicators
        if indicator["source_contour"] in {"K1", "K2"}
        and indicator["collection_type"] == "E"
    )
    if indicators:
        auto_share = round((auto_count / len(indicators)) * 100, 1)
    else:
        auto_share = 0
    ready_messages.append(f"Автоматически получаемые показатели: {auto_share}%")

    if not blocking_issues and not warning_issues:
        traffic_light = "green"
        traffic_label = "Готово к согласованию"
    elif blocking_issues:
        traffic_light = "red"
        traffic_label = "Есть блокирующие нарушения"
    else:
        traffic_light = "yellow"
        traffic_label = "Есть предупреждения"

    next_actions = []
    if form["status"] in {STATUS_DRAFT, STATUS_REWORK} and not blocking_issues:
        next_actions.append("submit")
    if form["status"] == STATUS_REVIEW:
        next_actions.extend(["return", "approve"])
    if form["status"] == STATUS_APPROVED:
        next_actions.append("publish")

    return {
        "form": form,
        "traffic_light": traffic_light,
        "traffic_label": traffic_label,
        "blocking_issues": blocking_issues,
        "warning_issues": warning_issues,
        "ready_messages": ready_messages,
        "next_actions": next_actions,
        "auto_share": auto_share,
    }


def dashboard_metrics(db):
    forms = db.execute("SELECT id, status FROM forms").fetchall()
    sources_total = db.execute("SELECT COUNT(*) FROM source_systems").fetchone()[0]
    published_total = sum(1 for row in forms if row["status"] == STATUS_PUBLISHED)
    review_total = sum(1 for row in forms if row["status"] == STATUS_REVIEW)

    blocking_forms = 0
    warning_forms = 0
    ready_forms = 0
    for row in forms:
        readiness = evaluate_form_readiness(db, row["id"])
        if readiness["traffic_light"] == "red":
            blocking_forms += 1
        elif readiness["traffic_light"] == "yellow":
            warning_forms += 1
        else:
            ready_forms += 1

    return {
        "forms_total": len(forms),
        "sources_total": sources_total,
        "published_total": published_total,
        "review_total": review_total,
        "blocking_forms": blocking_forms,
        "warning_forms": warning_forms,
        "ready_forms": ready_forms,
    }


with app.app_context():
    init_db()
    seed_db()


@app.route("/")
def index():
    db = get_db()
    metrics = dashboard_metrics(db)
    recent_events = db.execute(
        """
        SELECT approval_events.action, approval_events.actor_role, approval_events.comment, approval_events.created_at,
               forms.code AS form_code, forms.name AS form_name
        FROM approval_events
        JOIN forms ON forms.id = approval_events.form_id
        ORDER BY approval_events.id DESC
        LIMIT 6
        """
    ).fetchall()
    return render_template(
        "index.html",
        page_title="Главная",
        metrics=metrics,
        recent_events=recent_events,
    )


@app.route("/about-esep")
def about_esep():
    return render_template("about_esep.html", page_title="О проекте ESEP")


@app.route("/module-1")
def module_1():
    db = get_db()
    metrics = dashboard_metrics(db)
    forms_overview = db.execute(
        "SELECT id, code, name, status, owner FROM forms ORDER BY id DESC LIMIT 6"
    ).fetchall()
    return render_template(
        "module_1.html",
        page_title="Модуль 1",
        metrics=metrics,
        forms_overview=forms_overview,
    )


@app.route("/module-2")
def module_2():
    db = get_db()
    erafd_forms, overlap_matrix = build_erafd_summary(db)
    source_rows = db.execute(
        """
        SELECT id, code, name, owner, api_endpoint, update_frequency, key_field, status, indicator_catalog
        FROM source_systems
        ORDER BY code
        """
    ).fetchall()
    return render_template(
        "module_2.html",
        page_title="Модуль 2",
        erafd_forms=erafd_forms,
        overlap_matrix=overlap_matrix[:5],
        source_rows=source_rows,
    )


@app.route("/forms")
def forms():
    db = get_db()
    raw_forms = db.execute(
        """
        SELECT id, code, name, status, version, owner, legal_basis, registration_number, package_code
        FROM forms
        ORDER BY id DESC
        """
    ).fetchall()

    forms_data = []
    for row in raw_forms:
        readiness = evaluate_form_readiness(db, row["id"])
        forms_data.append(
            {
                "id": row["id"],
                "code": row["code"],
                "name": row["name"],
                "status": row["status"],
                "version": row["version"],
                "owner": row["owner"],
                "traffic_light": readiness["traffic_light"],
                "traffic_label": readiness["traffic_label"],
                "max_overlap": max(
                    (item["overlap_percent"] for item in calculate_overlap_analysis(db, row["id"])),
                    default=0,
                ),
            }
        )

    return render_template("forms.html", page_title="Реестр форм", forms_data=forms_data)


@app.route("/forms/<int:form_id>")
def form_detail(form_id):
    db = get_db()
    form = db.execute(
        """
        SELECT id, code, name, status, version, owner, legal_basis, registration_number, package_code, published_at
        FROM forms
        WHERE id = ?
        """,
        (form_id,),
    ).fetchone()

    if form is None:
        return redirect(url_for("forms"))

    form_indicators = db.execute(
        """
        SELECT form_indicators.id AS link_id,
               indicators.id AS indicator_id,
               indicators.code,
               indicators.name,
               indicators.description,
               form_indicators.source_contour,
               form_indicators.collection_type,
               form_indicators.justification,
               CASE
                   WHEN form_indicators.source_contour IN ('K1', 'K2')
                        AND form_indicators.collection_type = 'F'
                        AND TRIM(COALESCE(form_indicators.justification, '')) = ''
                   THEN 1
                   ELSE 0
               END AS requires_justification
        FROM form_indicators
        JOIN indicators ON indicators.id = form_indicators.indicator_id
        WHERE form_indicators.form_id = ?
        ORDER BY indicators.code
        """,
        (form_id,),
    ).fetchall()

    available_indicators = db.execute(
        """
        SELECT id, code, name, contour, collection_type
        FROM indicators
        WHERE id NOT IN (
            SELECT indicator_id
            FROM form_indicators
            WHERE form_id = ?
        )
        ORDER BY code
        """,
        (form_id,),
    ).fetchall()

    overlap_analysis = calculate_overlap_analysis(db, form_id)
    consolidation_candidates = [
        item for item in overlap_analysis if item["requires_consolidation"]
    ]
    readiness = evaluate_form_readiness(db, form_id)
    approval_events = db.execute(
        """
        SELECT action, actor_role, comment, created_at
        FROM approval_events
        WHERE form_id = ?
        ORDER BY id DESC
        """
        ,
        (form_id,),
    ).fetchall()

    return render_template(
        "form_detail.html",
        page_title=f"Форма {form['code']}",
        form=form,
        form_indicators=form_indicators,
        available_indicators=available_indicators,
        overlap_analysis=overlap_analysis,
        consolidation_candidates=consolidation_candidates,
        contour_options=["K1", "K2", "K3"],
        collection_type_options=["E", "F"],
        readiness=readiness,
        approval_events=approval_events,
    )


@app.route("/forms/<int:form_id>/add-indicator", methods=["POST"])
def add_indicator_to_form(form_id):
    indicator_id = request.form.get("indicator_id", "").strip()
    if indicator_id:
        db = get_db()
        indicator = db.execute(
            "SELECT id, contour, collection_type FROM indicators WHERE id = ?",
            (indicator_id,),
        ).fetchone()
        if indicator:
            db.execute(
                """
                INSERT OR IGNORE INTO form_indicators
                (form_id, indicator_id, source_contour, collection_type, justification)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    form_id,
                    indicator["id"],
                    indicator["contour"],
                    indicator["collection_type"],
                    "",
                ),
            )
            db.commit()
    return redirect(url_for("form_detail", form_id=form_id))


@app.route("/forms/<int:form_id>/update-indicator/<int:link_id>", methods=["POST"])
def update_form_indicator(form_id, link_id):
    db = get_db()
    source_contour = request.form.get("source_contour", "").strip()
    collection_type = request.form.get("collection_type", "").strip()
    justification = request.form.get("justification", "").strip()

    if source_contour not in {"K1", "K2", "K3"}:
        source_contour = "K3"
    if collection_type not in {"E", "F"}:
        collection_type = "F"
    if source_contour in {"K1", "K2"} and collection_type == "E":
        justification = ""

    db.execute(
        """
        UPDATE form_indicators
        SET source_contour = ?, collection_type = ?, justification = ?
        WHERE id = ? AND form_id = ?
        """,
        (source_contour, collection_type, justification, link_id, form_id),
    )
    db.commit()
    return redirect(url_for("form_detail", form_id=form_id))


@app.route("/forms/<int:form_id>/workflow", methods=["POST"])
def update_workflow(form_id):
    db = get_db()
    action = request.form.get("action", "").strip()
    comment = request.form.get("comment", "").strip()
    form = db.execute(
        "SELECT id, status FROM forms WHERE id = ?",
        (form_id,),
    ).fetchone()
    if form is None:
        return redirect(url_for("forms"))

    readiness = evaluate_form_readiness(db, form_id)
    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    if action == "submit" and "submit" in readiness["next_actions"]:
        db.execute(
            "UPDATE forms SET status = ? WHERE id = ?",
            (STATUS_REVIEW, form_id),
        )
        db.execute(
            """
            INSERT INTO approval_events (form_id, action, actor_role, comment, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (form_id, "Отправлена на согласование", "Методолог БНС", comment or "Без комментария", now),
        )
    elif action == "return" and "return" in readiness["next_actions"]:
        db.execute(
            "UPDATE forms SET status = ? WHERE id = ?",
            (STATUS_REWORK, form_id),
        )
        db.execute(
            """
            INSERT INTO approval_events (form_id, action, actor_role, comment, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (form_id, "Возвращена на доработку", "Юрист / согласующий", comment or "Требуется доработка", now),
        )
    elif action == "approve" and "approve" in readiness["next_actions"]:
        db.execute(
            "UPDATE forms SET status = ? WHERE id = ?",
            (STATUS_APPROVED, form_id),
        )
        db.execute(
            """
            INSERT INTO approval_events (form_id, action, actor_role, comment, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (form_id, "Согласована", "Руководитель-подписант", comment or "Форма согласована", now),
        )
    elif action == "publish" and "publish" in readiness["next_actions"]:
        registration_number = f"ЭКБ-{datetime.now().year}-{form_id:03d}"
        package_code = f"XML-{uuid.uuid4().hex[:6].upper()}"
        db.execute(
            """
            UPDATE forms
            SET status = ?, registration_number = ?, package_code = ?, published_at = ?
            WHERE id = ?
            """,
            (STATUS_PUBLISHED, registration_number, package_code, datetime.now().strftime("%Y-%m-%d"), form_id),
        )
        db.execute(
            """
            INSERT INTO approval_events (form_id, action, actor_role, comment, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                form_id,
                "Утверждена и опубликована",
                "Интеграция и реестр",
                comment or "Форма опубликована в ЕРАФД и подготовлена к синхронизации с ЭКБ",
                now,
            ),
        )

    db.commit()
    return redirect(url_for("form_detail", form_id=form_id))


@app.route("/create-form", methods=["GET", "POST"])
def create_form():
    error_message = None

    if request.method == "POST":
        code = request.form.get("code", "").strip()
        name = request.form.get("name", "").strip()
        owner = request.form.get("owner", "").strip()
        version = request.form.get("version", "").strip() or "1.0"
        legal_basis = request.form.get("legal_basis", "").strip()

        if not code or not name or not owner:
            error_message = "Заполни код, название и организацию-владельца."
        else:
            db = get_db()
            exists = db.execute("SELECT id FROM forms WHERE code = ?", (code,)).fetchone()

            if exists:
                error_message = "Форма с таким кодом уже существует."
            else:
                db.execute(
                    """
                    INSERT INTO forms (code, name, status, version, owner, legal_basis)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (code, name, STATUS_DRAFT, version, owner, legal_basis),
                )
                db.commit()
                return redirect(url_for("forms"))

    return render_template(
        "create_form.html",
        page_title="Создать форму",
        error_message=error_message,
    )


@app.route("/indicators")
def indicators():
    db = get_db()
    indicators_data = db.execute(
        """
        SELECT id, code, name, description, contour, collection_type
        FROM indicators
        ORDER BY id DESC
        """
    ).fetchall()
    return render_template(
        "indicators.html",
        page_title="Показатели",
        indicators_data=indicators_data,
    )


@app.route("/sources", methods=["GET", "POST"])
def sources():
    db = get_db()
    if request.method == "POST":
        code = request.form.get("code", "").strip()
        name = request.form.get("name", "").strip()
        owner = request.form.get("owner", "").strip()
        api_endpoint = request.form.get("api_endpoint", "").strip()
        update_frequency = request.form.get("update_frequency", "").strip()
        key_field = request.form.get("key_field", "").strip()
        status = request.form.get("status", "").strip() or "Черновик"
        indicator_catalog = request.form.get("indicator_catalog", "").strip()

        if code and name and owner and api_endpoint and update_frequency and key_field and indicator_catalog:
            db.execute(
                """
                INSERT OR IGNORE INTO source_systems
                (code, name, owner, api_endpoint, update_frequency, key_field, status, indicator_catalog)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    code,
                    name,
                    owner,
                    api_endpoint,
                    update_frequency,
                    key_field,
                    status,
                    indicator_catalog,
                ),
            )
            db.commit()
            return redirect(url_for("sources"))

    source_rows = db.execute(
        """
        SELECT id, code, name, owner, api_endpoint, update_frequency, key_field, status, indicator_catalog
        FROM source_systems
        ORDER BY code
        """
    ).fetchall()
    return render_template(
        "sources.html",
        page_title="Интеграция и источники",
        source_rows=source_rows,
    )


@app.route("/erafd")
def erafd():
    db = get_db()
    erafd_forms, overlap_matrix = build_erafd_summary(db)
    return render_template(
        "erafd.html",
        page_title="ЕРАФД",
        erafd_forms=erafd_forms,
        overlap_matrix=overlap_matrix,
    )


if __name__ == "__main__":
    app.run(debug=True)
