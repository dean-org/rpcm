"""Create the local admin and reusable dashboard objects in Superset."""
import json
import os

from superset import db
from superset.extensions import appbuilder


def data_source(name, host, database_name):
    from superset.models.core import Database

    database = db.session.query(Database).filter_by(database_name=name).one_or_none()
    if database is None:
        database = Database(database_name=name)
        db.session.add(database)
    password = os.environ["RPCMS_REPORTING_PASSWORD"]
    database.set_sqlalchemy_uri(
        f"postgresql+psycopg2://rpcms_reporting:{password}@{host}:5432/{database_name}"
    )
    database.expose_in_sqllab = False
    db.session.flush()
    return database


def dataset(database, table_name):
    from superset.connectors.sqla.models import SqlaTable

    table = db.session.query(SqlaTable).filter_by(
        database_id=database.id, schema="rpcms_reporting", table_name=table_name
    ).one_or_none()
    if table is None:
        table = SqlaTable(database=database, schema="rpcms_reporting", table_name=table_name)
        db.session.add(table)
        db.session.flush()
        table.fetch_metadata()
    return table


def chart(dashboard, table, title, viz_type, controls):
    from superset.models.slice import Slice

    existing = next((item for item in dashboard.slices if item.slice_name == title), None)
    if existing is not None:
        return existing
    item = Slice(
        slice_name=title, datasource_id=table.id, datasource_type="table", viz_type=viz_type,
        params=json.dumps({
            "datasource": f"{table.id}__table", "viz_type": viz_type,
            "time_range": "No filter", **controls,
        }),
    )
    dashboard.slices.append(item)
    db.session.flush()
    return item


def layout(dashboard, sections):
    tree = {
        "DASHBOARD_VERSION_KEY": "v2",
        "ROOT_ID": {"id": "ROOT_ID", "type": "ROOT", "children": ["GRID_ID"]},
        "GRID_ID": {"id": "GRID_ID", "type": "GRID", "children": [], "parents": ["ROOT_ID"]},
        "HEADER_ID": {
            "id": "HEADER_ID", "type": "HEADER", "children": [],
            "meta": {"text": dashboard.dashboard_title},
        },
    }
    parents = ["ROOT_ID", "GRID_ID"]
    for number, (heading, heading_height, charts, chart_height) in enumerate(sections):
        row_key = f"ROW-{number}"
        text_key = f"MARKDOWN-{number}"
        tree["GRID_ID"]["children"].extend([text_key, row_key])
        tree[text_key] = {
            "id": text_key, "type": "MARKDOWN", "children": [], "parents": parents,
            "meta": {"width": 12, "height": heading_height, "code": heading},
        }
        tree[row_key] = {
            "id": row_key, "type": "ROW", "children": [], "parents": parents,
            "meta": {"background": "BACKGROUND_TRANSPARENT"},
        }
        for item in charts:
            key = f"CHART-{item.id}"
            tree[row_key]["children"].append(key)
            tree[key] = {
                "id": key, "type": "CHART", "children": [], "parents": [*parents, row_key],
                "meta": {
                    "chartId": item.id, "uuid": str(item.uuid), "sliceName": item.slice_name,
                    "width": 12 // len(charts), "height": chart_height,
                },
            }
    return json.dumps(tree)


def setup():
    from superset.models.dashboard import Dashboard

    security = appbuilder.sm
    admin = security.find_user(username="admin")
    if admin is None:
        admin = security.add_user(
            "admin", "RPCMS", "Administrator", "admin@example.test",
            security.find_role("Admin"), os.environ["RPCMS_SUPERSET_ADMIN_PASSWORD"],
        )
    if admin is None:
        raise RuntimeError("Could not create the Superset admin account")

    registry = data_source("RPCMS Registry", os.environ["RPCMS_REGISTRY_POSTGRES"], "refugee_registry")
    pbms = data_source("RPCMS PBMS", "refugee-pbms-postgres", "pbms")
    dashboard = db.session.query(Dashboard).filter_by(slug="rpcms-national-dashboard").one_or_none()
    if dashboard is None:
        dashboard = Dashboard(dashboard_title="RPCMS National Dashboard", slug="rpcms-national-dashboard",
                              published=True, owners=[admin], json_metadata="{}")
        db.session.add(dashboard)
        db.session.flush()

    metadata = json.loads(dashboard.json_metadata or "{}")
    if metadata.get("rpcms_layout_version") == 4:
        source = dataset(registry, "pmt_by_settlement")
        for column in source.columns:
            if column.column_name == "pmt_score_coverage_pct" and column.verbose_name == "Coverage (%)":
                column.verbose_name = "PMT score coverage (%)"
        colors = metadata.get("label_colors", {})
        if "Unspecified" in colors:
            colors.setdefault("No settlement recorded", colors.pop("Unspecified"))
            dashboard.json_metadata = json.dumps(metadata)
        db.session.commit()
        return

    overview = dataset(registry, "registry_overview")
    overview.fetch_metadata()
    indicators = [
        chart(dashboard, overview, title, "big_number_total", {
            "metric": {"expressionType": "SQL", "sqlExpression": f"MAX({column})",
                       "label": title, "hasCustomLabel": True},
            "y_axis_format": ",d",
        })
        for title, column in [
            ("Active households", "active_households"),
            ("Verified partners", "verified_partners"),
            ("Surveyed households", "surveyed_households"),
            ("Pending ODK PMT updates", "pending_pmt_updates"),
        ]
    ]

    def table(database, name, title):
        source = dataset(database, name)
        return chart(dashboard, source, title, "table", {
            "query_mode": "raw", "all_columns": [column.column_name for column in source.columns],
            "row_limit": 1000, "page_length": 10, "show_cell_bars": False,
        })

    retired = {"Authenticated assistance events", "Assistance by settlement and type",
               "Assistance by partner and settlement", "Partner performance by settlement",
               "PMT score coverage by settlement"}
    dashboard.slices = [item for item in dashboard.slices if item.slice_name not in retired]
    source = dataset(registry, "pmt_by_settlement")
    labels = {
        "settlement": "Settlement", "active_households": "Households",
        "households_with_approved_survey": "Surveyed", "households_with_score": "Scored",
        "pmt_score_coverage_pct": "PMT score coverage (%)", "average_latest_pmt_score": "Mean PMT",
    }
    for column in source.columns:
        column.verbose_name = labels.get(column.column_name, column.verbose_name)

    def total(column):
        return {"expressionType": "SQL", "sqlExpression": f"SUM({column})",
                "label": labels[column], "hasCustomLabel": True}

    breakdown = chart(dashboard, source, "Active households by settlement", "pie", {
        "groupby": ["settlement"], "metric": total("active_households"),
        "donut": True, "show_labels": True, "label_type": "key_value",
        "show_legend": False, "color_scheme": "supersetColors",
    })
    survey = chart(dashboard, source, "Survey and scoring by settlement", "echarts_timeseries_bar", {
        "x_axis": "settlement", "metrics": [total("households_with_approved_survey"),
                                           total("households_with_score")],
        "show_legend": True, "show_value": True, "y_axis_format": ",d",
    })
    metadata["rpcms_layout_version"] = 4
    metadata.setdefault("label_colors", {}).update({
        "Surveyed": "#008879", "Scored": "#6351ce", "Pagirinya": "#e76b34",
        "Bidibidi": "#0679ba", "No settlement recorded": "#ce8a0a",
    })
    colors = ["#1565ac", "#8043af", "#008578", "#b95715"]
    dashboard.css = "\n".join(
        f".dashboard-chart-id-{item.id} {{border-top:4px solid {color};}} "
        f".dashboard-chart-id-{item.id} .header-line {{color:{color} !important;}}"
        for item, color in zip(indicators, colors)
    )
    dashboard.position_json = layout(dashboard, [
        ("## Registry overview", 9, indicators, 18),
        ("## ODK surveys and PMT\nSurveyed counts households with a survey date. Scored counts households with a PMT score.",
         13, [breakdown, survey], 36),
        ("## Settlement details\nCoverage is the percentage of active households with a PMT score.", 13, [
            table(registry, "pmt_by_settlement", "Survey and PMT coverage by settlement"),
        ], 35),
        ("## PBMS commitments and entitlements\nFunding and entitlement amounts come from PBMS.", 12, [
            table(pbms, "programme_entitlements", "Entitlements by programme and status"),
            table(pbms, "amp_funding", "Funding by AMP record status"),
        ], 30),
    ])
    dashboard.json_metadata = json.dumps(metadata)
    db.session.commit()


if __name__ == "__main__":
    from superset.app import create_app

    app = create_app()
    with app.app_context():
        setup()
