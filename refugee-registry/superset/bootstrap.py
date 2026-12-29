"""Create the local admin and reusable dashboard objects in Superset."""
import json
import os

from superset import db
from superset.extensions import appbuilder


def data_source(name, uri_variable, host, database_name):
    from superset.models.core import Database

    database = db.session.query(Database).filter_by(database_name=name).one_or_none()
    if database is None:
        database = Database(database_name=name)
        db.session.add(database)
    uri = os.environ.get(uri_variable)
    if not uri:
        if os.environ.get("RPCMS_SUPERSET_METADATA_URI"):
            raise RuntimeError(f"Missing reporting database URI in {uri_variable}")
        password = os.environ["RPCMS_REPORTING_PASSWORD"]
        uri = f"postgresql+psycopg2://rpcms_reporting:{password}@{host}:5432/{database_name}"
    database.set_sqlalchemy_uri(uri)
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


def layout(dashboard, rows):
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
    for number, (charts, chart_height) in enumerate(rows):
        row_key = f"ROW-{number}"
        tree["GRID_ID"]["children"].append(row_key)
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

    registry = data_source("RPCMS Registry", "RPCMS_REGISTRY_REPORTING_URI",
                           os.environ.get("RPCMS_REGISTRY_POSTGRES"), "refugee_registry")
    data_source("RPCMS PBMS", "RPCMS_PBMS_REPORTING_URI", "refugee-pbms-postgres", "pbms")
    dashboard = db.session.query(Dashboard).filter_by(slug="rpcms-national-dashboard").one_or_none()
    if dashboard is None:
        dashboard = Dashboard(dashboard_title="RPCMS National Dashboard", slug="rpcms-national-dashboard",
                              published=True, owners=[admin], json_metadata="{}")
        db.session.add(dashboard)
        db.session.flush()

    metadata = json.loads(dashboard.json_metadata or "{}")
    if metadata.get("rpcms_layout_version") == 9:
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

    rounds = dataset(registry, "pmt_rounds")
    settlements = dataset(registry, "pmt_settlement_rounds")
    labels = {
        "settlement": "Settlement", "survey_round": "Round", "households": "Households",
        "approved_households": "Surveyed", "scored_households": "Scored",
        "survey_pct": "Survey (%)", "scored_pct": "Scored (%)", "mean_pmt": "Average PMT",
        "matched_households": "All three rounds", "matched_mean": "Same households avg.",
    }
    for source in (rounds, settlements):
        for column in source.columns:
            if column.column_name in labels:
                column.verbose_name = labels[column.column_name]

    summary = chart(dashboard, rounds, "Overall Average PMT Score", "table", {
        "query_mode": "raw", "row_limit": 100, "show_cell_bars": False,
        "all_columns": ["survey_round", "approved_households", "scored_households", "mean_pmt"],
    })
    round_metrics = [
        {"expressionType": "SQL", "hasCustomLabel": True, "label": name,
         "sqlExpression": f"MAX(mean_pmt) FILTER (WHERE survey_round = '{name}')"}
        for name in ("Baseline", "Midline", "Endline")
    ]
    comparison = chart(dashboard, settlements, "Average PMT by settlement", "echarts_timeseries_bar", {
        "x_axis": "settlement", "show_value": True, "show_legend": True, "y_axis_format": ".1f",
        "metrics": round_metrics,
    })
    # The active household count is repeated for each round in the source view.
    scores = chart(dashboard, settlements, "PMT scores by settlement", "table", {
        "query_mode": "aggregate", "groupby": ["settlement"], "row_limit": 10000,
        "page_length": 5, "show_cell_bars": False,
        "metrics": [
            {"expressionType": "SQL", "hasCustomLabel": True, "label": "Households",
             "sqlExpression": "MAX(households)"},
            *[dict(metric, label=metric["label"] + " PMT",
                   sqlExpression=f"COALESCE(({metric['sqlExpression']})::text, '—')")
              for metric in round_metrics],
        ],
    })
    # Detach older demo charts while keeping them in Superset's Charts library.
    retired = {
        "Authenticated assistance events", "Assistance by settlement and type",
        "Assistance by partner and settlement", "Partner performance by settlement",
        "PMT score coverage by settlement", "Survey and scoring by settlement",
        "Survey and PMT coverage by settlement", "Mean PMT score by survey round",
        "Approved households and scores by round", "All scored households",
        "Same households across all three rounds", "Survey and score coverage by round",
        "Active households by settlement", "Entitlements by programme and status",
        "Funding by AMP record status", "National PMT by round", "Household coverage by survey round",
    }
    dashboard.slices = [item for item in dashboard.slices if item.slice_name not in retired]
    metadata["rpcms_layout_version"] = 9
    metadata.setdefault("label_colors", {}).update({
        "Baseline": "#1565ac", "Midline": "#008578", "Endline": "#8043af",
    })
    colors = ["#1565ac", "#8043af", "#008578", "#b95715"]
    dashboard.css = "\n".join(
        f".dashboard-chart-id-{item.id} {{border-top:4px solid {color};}} "
        f".dashboard-chart-id-{item.id} .header-line {{color:{color} !important;}}"
        for item, color in zip(indicators, colors)
    )
    rows = [(indicators, 16), ([comparison, summary], 32), ([scores], 31)]
    included = {item.id for charts, _ in rows for item in charts}
    for item in dashboard.slices:
        if item.id not in included:
            rows.append(([item], 32))
    dashboard.position_json = layout(dashboard, rows)
    dashboard.json_metadata = json.dumps(metadata)
    db.session.commit()


if __name__ == "__main__":
    from superset.app import create_app

    app = create_app()
    with app.app_context():
        setup()
