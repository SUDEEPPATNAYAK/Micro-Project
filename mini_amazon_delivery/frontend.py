"""Streamlit Logistics Operations Console for Mini Delivery Route Planner.

Start the backend first (uvicorn app:app), then:

    streamlit run frontend.py

This UI talks strictly to the REST API through ui_helpers.ApiClient (never to
SQLite directly). Set DELIVERY_API_URL if the API is not on http://127.0.0.1:8000.
"""
import html
import os
from datetime import date, time, timedelta
from urllib.parse import quote

import streamlit as st
import streamlit.components.v1 as components

import ui_helpers as ui
from road_graph import draw_graph

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
TYPE_BELOW = "(type a custom address below)"

PAGE_ICONS = {
    "Dashboard": "📊",
    "Add Package": "📦",
    "Package Management": "📋",
    "Route Planner": "🗺️",
    "Testing": "🧪",
}


def get_client():
    return ui.ApiClient()


def flash(kind, message):
    """Remember a message (kind = success / error / warning / info) for the next page run."""
    st.session_state["flash"] = (kind, message)


def show_flash():
    item = st.session_state.pop("flash", None)
    if item:
        getattr(st, item[0])(item[1])


def expect_ok(status, data):
    if status != 200:
        raise ui.ApiError(ui.error_text(data))
    return data


def jump_to_route_planner(package_id):
    """Callback to switch to Route Planner with a specific package selected."""
    st.session_state["nav_page"] = "Route Planner"
    st.session_state["route_pkg_select"] = package_id


def inject_styles():
    st.markdown(
        """
        <style>
        .block-container {
            padding-top: 1.35rem;
            padding-bottom: 2.5rem;
        }
        [data-testid="stMetric"] {
            background: var(--secondary-background-color, rgba(148, 163, 184, 0.08));
            border: 1px solid rgba(148, 163, 184, 0.28);
            border-radius: 12px;
            padding: 14px 16px;
        }
        [data-testid="stMetricLabel"] {
            font-size: 0.82rem;
            opacity: 0.8;
            font-weight: 600;
        }
        [data-testid="stMetricValue"] {
            font-size: 1.65rem;
            font-weight: 700;
        }
        .hero-header {
            background: linear-gradient(135deg, #0b1324 0%, #172554 55%, #2563eb 100%);
            color: #f8fafc;
            padding: 18px 22px;
            border-radius: 14px;
            margin-bottom: 1.15rem;
            border: 1px solid rgba(59, 130, 246, 0.35);
            box-shadow: 0 4px 16px rgba(15, 23, 42, 0.16);
        }
        .hero-header h1 {
            margin: 0;
            font-size: 1.5rem;
            font-weight: 700;
            color: #ffffff;
            letter-spacing: -0.01em;
        }
        .hero-header p {
            margin: 4px 0 0 0;
            font-size: 0.9rem;
            color: #cbd5e1;
        }
        .sidebar-brand {
            background: linear-gradient(135deg, #0b1324 0%, #1e293b 100%);
            border: 1px solid rgba(59, 130, 246, 0.35);
            border-radius: 12px;
            padding: 13px 14px;
            margin-bottom: 0.75rem;
            color: #f8fafc;
        }
        .sidebar-brand-title {
            font-size: 1.02rem;
            font-weight: 700;
            color: #ffffff;
            margin: 0;
        }
        .sidebar-brand-sub {
            font-size: 0.76rem;
            color: #93c5fd;
            margin: 2px 0 0 0;
        }
        .conn-pill {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            padding: 4px 10px;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 600;
            margin-bottom: 6px;
        }
        .conn-online {
            background: rgba(22, 163, 74, 0.15);
            color: #22c55e;
            border: 1px solid rgba(34, 197, 94, 0.4);
        }
        .conn-offline {
            background: rgba(239, 68, 68, 0.15);
            color: #f87171;
            border: 1px solid rgba(248, 113, 113, 0.4);
        }
        .urgency-strip {
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 10px;
            margin: 10px 0 14px 0;
        }
        .urgency-card {
            border-radius: 10px;
            padding: 10px 14px;
            border: 1px solid rgba(148, 163, 184, 0.28);
            background: var(--secondary-background-color, rgba(148, 163, 184, 0.08));
        }
        .urgency-overdue { border-left: 4px solid #ef4444; }
        .urgency-24h { border-left: 4px solid #f59e0b; }
        .urgency-ok { border-left: 4px solid #22c55e; }
        .urgency-label { font-size: 0.78rem; font-weight: 600; opacity: 0.8; }
        .urgency-val { font-size: 1.25rem; font-weight: 700; margin-top: 2px; }
        .route-pill-row {
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            gap: 6px;
            margin: 8px 0 12px 0;
        }
        .route-stop-pill {
            background: #dcfce7;
            color: #166534;
            border: 1px solid #86efac;
            padding: 4px 10px;
            border-radius: 999px;
            font-size: 0.82rem;
            font-weight: 600;
        }
        .route-hub-pill {
            background: #fef3c7;
            color: #92400e;
            border: 1px solid #fcd34d;
            padding: 4px 10px;
            border-radius: 999px;
            font-size: 0.82rem;
            font-weight: 600;
        }
        .route-arrow {
            opacity: 0.7;
            font-weight: 700;
        }
        .timeline-box {
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            gap: 8px;
            padding: 10px 12px;
            border-radius: 10px;
            border: 1px solid rgba(148, 163, 184, 0.28);
            background: var(--secondary-background-color, rgba(148, 163, 184, 0.08));
            margin: 8px 0 12px 0;
        }
        .step-chip {
            padding: 3px 10px;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 600;
            border: 1px solid rgba(59, 130, 246, 0.45);
            background: rgba(37, 99, 235, 0.14);
            color: #60a5fa;
        }
        .step-chip-blocked {
            padding: 3px 10px;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 600;
            border: 1px solid rgba(245, 158, 11, 0.45);
            background: rgba(245, 158, 11, 0.14);
            color: #fbbf24;
        }
        .bar-track {
            background: rgba(148, 163, 184, 0.22);
            border-radius: 999px;
            height: 8px;
            overflow: hidden;
        }
        [data-testid="stSidebar"] div[role="radiogroup"] > label:nth-of-type(1) p::before { content: "📊 "; }
        [data-testid="stSidebar"] div[role="radiogroup"] > label:nth-of-type(2) p::before { content: "📦 "; }
        [data-testid="stSidebar"] div[role="radiogroup"] > label:nth-of-type(3) p::before { content: "📋 "; }
        [data-testid="stSidebar"] div[role="radiogroup"] > label:nth-of-type(4) p::before { content: "🗺️ "; }
        [data-testid="stSidebar"] div[role="radiogroup"] > label:nth-of-type(5) p::before { content: "🧪 "; }
        </style>
        """,
        unsafe_allow_html=True,
    )


def page_header(title, subtitle):
    st.markdown(
        f"<div class='hero-header'><h1>{html.escape(title)}</h1>"
        f"<p>{html.escape(subtitle)}</p></div>",
        unsafe_allow_html=True,
    )


def package_column_config():
    return {
        "ID": st.column_config.TextColumn("ID", width="small"),
        "Priority": st.column_config.NumberColumn("Priority", format="P%d", width="small"),
        "Urgency": st.column_config.TextColumn("SLA", width="small"),
        "Distance (km)": st.column_config.NumberColumn("Distance (km)", format="%.1f km", width="small"),
        "Status": st.column_config.TextColumn("Status", width="small"),
        "Route": st.column_config.TextColumn("Route Path", width="large"),
    }


def render_html_frame(html_str, height=520):
    if hasattr(st, "iframe"):
        st.iframe(html_str, height=height)
    else:
        components.html(html_str, height=height)


def render_route_pills(path):
    if not path:
        return
    parts = []
    for idx, stop in enumerate(path):
        cls = "route-hub-pill" if idx == 0 else "route-stop-pill"
        parts.append(f"<span class='{cls}'>{html.escape(stop)}</span>")
        if idx < len(path) - 1:
            parts.append("<span class='route-arrow'>→</span>")
    st.markdown(f"<div class='route-pill-row'>{''.join(parts)}</div>", unsafe_allow_html=True)


def render_status_timeline(current, has_route):
    """Show the current status and exact allowed next steps from ALLOWED_TRANSITIONS."""
    allowed = ui.next_statuses(current)
    chips = [f"<span><strong>Current:</strong> {ui.status_badge_html(current)}</span>"]
    if not allowed:
        chips.append("<span class='route-arrow'>→</span>")
        chips.append("<span><strong>Final state</strong> (no further transitions)</span>")
    else:
        chips.append("<span class='route-arrow'>→</span>")
        chips.append("<span><strong>Allowed next:</strong></span>")
        for nxt in allowed:
            if nxt == "DELIVERED" and not has_route:
                chips.append(f"<span class='step-chip-blocked'>{html.escape(nxt)} (needs route)</span>")
            else:
                chips.append(f"<span class='step-chip'>{html.escape(nxt)}</span>")
    st.markdown(f"<div class='timeline-box'>{''.join(chips)}</div>", unsafe_allow_html=True)


def render_offline_panel(client, detail):
    page_header("Backend Offline", "Unable to reach the FastAPI delivery service")
    st.error(f"Could not connect to API at `{client.base_url}` ({detail}).")
    with st.container(border=True):
        st.subheader("How to start the backend")
        st.write("Open a terminal in the project directory and run:")
        st.code("uvicorn app:app --reload", language="bash")
        if st.button("Retry connection", type="primary"):
            st.rerun()


# ---------- Dashboard ----------

def page_dashboard(client):
    page_header("Operations Dashboard", "Live delivery queue, SLA urgency alerts, and one-click dispatch actions")
    show_flash()

    with st.spinner("Loading live operations data..."):
        stats = ui.get_json(client, "/stats")
        packages = ui.get_json(client, "/packages", params={"sort_by": "priority"})
        roads = ui.get_json(client, "/roads")

    open_roads = sum(1 for r in roads if not r["blocked"])
    blocked_roads = len(roads) - open_roads
    total = stats["total"]
    completion_pct = round((stats["delivered"] / total) * 100) if total else 0

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Total Packages", total, f"{stats['in_transit']} in transit")
    c2.metric("Pending", stats["pending"], "Awaiting dispatch")
    c3.metric("Delivered", stats["delivered"], f"{completion_pct}% complete")
    c4.metric("Failed / No Route", stats["failed_or_unavailable"], f"{stats['no_route']} no route")
    c5.metric("Road Network", f"{open_roads}/{len(roads)} open", f"{blocked_roads} blocked")

    buckets = ui.classify_deadline_urgency(packages)
    overdue_n = len(buckets["overdue"])
    due24_n = len(buckets["due_24h"])
    ontrack_n = len(buckets["on_track"])
    st.markdown(
        "<div class='urgency-strip'>"
        f"<div class='urgency-card urgency-overdue'><div class='urgency-label'>Overdue (Undelivered)</div>"
        f"<div class='urgency-val'>{overdue_n}</div></div>"
        f"<div class='urgency-card urgency-24h'><div class='urgency-label'>Due within 24h</div>"
        f"<div class='urgency-val'>{due24_n}</div></div>"
        f"<div class='urgency-card urgency-ok'><div class='urgency-label'>On Schedule (&gt; 24h)</div>"
        f"<div class='urgency-val'>{ontrack_n}</div></div>"
        "</div>",
        unsafe_allow_html=True,
    )
    if overdue_n:
        urgent_ids = ", ".join(p["package_id"] for p in buckets["overdue"][:6])
        st.warning(f"**Overdue packages requiring attention:** {urgent_ids}")
    elif due24_n:
        soon_ids = ", ".join(p["package_id"] for p in buckets["due_24h"][:6])
        st.info(f"**Due within 24 hours:** {soon_ids}")

    missing_count = sum(1 for p in packages if p["status"] != "DELIVERED" and not p.get("route_path"))
    existing_ids = {p["package_id"] for p in packages}
    extra_remaining = sum(1 for sp in ui.EXTRA_DEMO_PACKAGES if sp["package_id"] not in existing_ids)

    act1, act2, act3 = st.columns([1.3, 1.3, 0.9])
    with act1:
        if st.button("Calculate missing routes", type="primary", width="stretch", disabled=missing_count == 0):
            with st.spinner("Calculating missing routes..."):
                summary = ui.calculate_missing_routes(client.request, packages)
            flash(
                "success",
                f"Processed {summary['targeted']} package(s): "
                f"{summary['calculated']} routed, {summary['unreachable']} unreachable.",
            )
            st.rerun()
    with act2:
        if st.button(
            f"Load extra demo records ({extra_remaining})" if extra_remaining else "Extra demo records loaded",
            width="stretch",
            disabled=extra_remaining == 0,
            help="Add 10 multi-status shipments across all stops to explore the dashboard.",
        ):
            with st.spinner("Seeding extra demo shipments..."):
                res = ui.seed_extra_packages(client.request)
            flash(
                "success",
                f"Loaded {res['added']} new shipment(s), routed {res['routed']}, updated {res['status_updated']} status(es).",
            )
            st.rerun()
    with act3:
        if st.button("Refresh", width="stretch"):
            st.rerun()

    col_left, col_right = st.columns(2)
    with col_left:
        with st.container(border=True):
            st.subheader("Status breakdown")
            status_rows = [
                ("Pending", stats["pending"], "#f59e0b"),
                ("In Transit", stats["in_transit"], "#3b82f6"),
                ("Delivered", stats["delivered"], "#22c55e"),
                ("Failed", stats["failed"], "#ef4444"),
                ("No Route", stats["no_route"], "#f97316"),
            ]
            for label, count, color in status_rows:
                pct = int((count / total) * 100) if total else 0
                st.markdown(
                    f"<div style='margin-bottom:8px;'>"
                    f"<div style='display:flex;justify-content:space-between;font-size:0.86rem;margin-bottom:3px;'>"
                    f"<span style='font-weight:600;'>{label}</span>"
                    f"<span style='opacity:0.8;'>{count} ({pct}%)</span></div>"
                    f"<div class='bar-track'>"
                    f"<div style='width:{pct}%;background:{color};height:100%;border-radius:999px;'></div>"
                    f"</div></div>",
                    unsafe_allow_html=True,
                )

    with col_right:
        with st.container(border=True):
            st.subheader("Packages by priority")
            prio_data = ui.priority_breakdown(packages)
            st.bar_chart(
                {row["Priority"]: row["Packages"] for row in prio_data},
                height=210,
                color="#2563eb",
            )

    st.subheader("Active delivery queue (click any row for quick actions)")
    queue = [p for p in packages if p["status"] != "DELIVERED"]
    f1, f2 = st.columns([1.6, 1.4])
    search_q = f1.text_input("Search queue", placeholder="Search ID, customer, address, or stop...", key="dash_q")
    sla_filter = f2.segmented_control(
        "SLA window",
        ["All open", "Overdue", "Due < 24h", "On schedule"],
        default="All open",
        key="dash_sla_seg",
    )
    prio_filter = st.pills(
        "Priority filter",
        [1, 2, 3, 4, 5],
        selection_mode="multi",
        default=[1, 2, 3, 4, 5],
        format_func=lambda p: f"P{p}",
        key="dash_prio_pills",
    )

    filtered_queue = ui.filter_packages(queue, search_text=search_q, priorities=prio_filter or [])
    if sla_filter == "Overdue":
        filtered_queue = [p for p in filtered_queue if ui.deadline_urgency(p["deadline"], p["status"]) == "OVERDUE"]
    elif sla_filter == "Due < 24h":
        filtered_queue = [p for p in filtered_queue if ui.deadline_urgency(p["deadline"], p["status"]) == "DUE_24H"]
    elif sla_filter == "On schedule":
        filtered_queue = [p for p in filtered_queue if ui.deadline_urgency(p["deadline"], p["status"]) == "ON_TRACK"]

    if filtered_queue:
        table_event = st.dataframe(
            ui.package_rows(filtered_queue),
            width="stretch",
            hide_index=True,
            column_config=package_column_config(),
            on_select="rerun",
            selection_mode="single-row",
            key="dash_queue_tbl",
        )
        selected_rows = table_event.selection.rows if table_event and table_event.selection else []
        if selected_rows:
            sel_pkg = filtered_queue[selected_rows[0]]
            pid = sel_pkg["package_id"]
            with st.container(border=True):
                st.markdown(
                    f"**Quick Dispatch: {pid}** — {html.escape(sel_pkg['customer_name'])} "
                    f"({html.escape(sel_pkg['node'])}) &nbsp;|&nbsp; {ui.status_badge_html(sel_pkg['status'])}",
                    unsafe_allow_html=True,
                )
                if sel_pkg.get("route_path"):
                    render_route_pills(sel_pkg["route_path"])
                has_route = bool(sel_pkg.get("route_path"))
                allowed = ui.next_statuses(sel_pkg["status"])
                btn_cols = st.columns(2 + len(allowed))
                if btn_cols[0].button("Calculate Route", key=f"dash_rt_{pid}", width="stretch"):
                    expect_ok(*client.post(f"/packages/{quote(pid, safe='')}/route"))
                    flash("success", f"Route updated for {pid}.")
                    st.rerun()
                btn_cols[1].button(
                    "Open in Route Planner →",
                    key=f"dash_jump_{pid}",
                    width="stretch",
                    on_click=jump_to_route_planner,
                    args=(pid,),
                )
                for idx, nxt in enumerate(allowed):
                    disabled = nxt == "DELIVERED" and not has_route
                    if btn_cols[2 + idx].button(
                        f"→ {nxt}",
                        key=f"dash_st_{pid}_{nxt}",
                        disabled=disabled,
                        width="stretch",
                        help="Calculate a route first" if disabled else None,
                    ):
                        expect_ok(*client.patch(f"/packages/{quote(pid, safe='')}/status", json={"status": nxt}))
                        flash("success", f"{pid}: {sel_pkg['status']} → {nxt}")
                        st.rerun()
    elif queue:
        st.info("No open packages match the current filters.")
    else:
        st.info("All deliveries are complete or no packages exist yet. Add one on the 'Add Package' page.")


# ---------- Add Package ----------

def page_add_package(client):
    page_header("Add Package", "Register shipments with live stop preview, inline validation, or CSV bulk import")
    show_flash()
    addresses = ui.get_json(client, "/addresses")
    existing = ui.get_json(client, "/packages")
    suggested_id = ui.suggest_package_id(existing)
    tab_one, tab_csv = st.tabs(["Add one package", "Upload CSV"])

    with tab_one:
        addr_map = {f"{a['address']}  [{a['node']}]": a for a in addresses}

        # Interactive quick-fill presets
        p_col1, p_col2, p_col3 = st.columns([1.2, 1.2, 2.0])
        if p_col1.button("Quick-fill urgent sample", width="stretch"):
            st.session_state["add_prefill_name"] = "Meenakshi Sundaram"
            st.session_state["add_prefill_prio"] = 1
            st.session_state["add_prefill_typed"] = ""
        if p_col2.button("Clear customer & custom", width="stretch"):
            st.session_state["add_prefill_name"] = ""
            st.session_state["add_prefill_prio"] = 3
            st.session_state["add_prefill_typed"] = ""

        # Reactive destination selector so users can preview stop mapping live
        known_choice = st.selectbox(
            "Known delivery address (live stop preview)",
            [TYPE_BELOW] + list(addr_map),
            index=1 if addr_map else 0,
            key="add_known_addr",
        )
        if known_choice in addr_map:
            info = addr_map[known_choice]
            st.caption(
                f"📍 Preview stop: **{info['node']}** (`{info['latitude']:.4f}, {info['longitude']:.4f}`)"
            )

        with st.form("add_package_form"):
            st.markdown("**1. Shipment Identity**")
            col1, col2 = st.columns(2)
            package_id = col1.text_input(
                "Package ID",
                value=suggested_id,
                placeholder="PKG010",
                help="3-20 characters: letters, digits, or hyphens.",
            )
            customer = col2.text_input(
                "Customer name",
                value=st.session_state.get("add_prefill_name", ""),
                placeholder="e.g. Kiran Patel",
            )

            st.markdown("**2. Custom Address Override (Optional)**")
            typed = st.text_input(
                "Custom delivery address",
                value=st.session_state.get("add_prefill_typed", ""),
                placeholder="Leave blank to use the selected known address above",
                help="If filled in, this typed address overrides the dropdown selection above.",
            )

            st.markdown("**3. Priority & SLA Deadline**")
            col3, col4, col5 = st.columns(3)
            default_prio = st.session_state.get("add_prefill_prio", 3)
            priority = col3.selectbox(
                "Priority",
                [1, 2, 3, 4, 5],
                index=default_prio - 1,
                format_func=ui.priority_label,
            )
            due_date = col4.date_input("Deadline date", value=date.today() + timedelta(days=1))
            due_time = col5.time_input("Deadline time", value=time(18, 0))
            submitted = st.form_submit_button("Add package", type="primary")

        if submitted:
            selected_addr = addr_map[known_choice]["address"] if known_choice in addr_map else ""
            address = typed.strip() or selected_addr
            field_errors = ui.validate_add_package_inputs(package_id, customer, address)
            if field_errors:
                for field_name, msg in field_errors.items():
                    st.error(f"**{field_name.replace('_', ' ').title()}:** {msg}")
            else:
                payload = {
                    "package_id": package_id,
                    "customer_name": customer,
                    "address": address,
                    "priority": int(priority),
                    "deadline": ui.combine_deadline(due_date, due_time),
                }
                with st.spinner("Resolving address and registering package..."):
                    status, data = client.post("/packages", json=payload)
                if status == 201:
                    st.success(
                        f"Package {data['package_id']} registered and mapped to stop **{data['node']}**."
                    )
                    with st.container(border=True):
                        st.markdown("#### Shipment Confirmation")
                        r1, r2, r3, r4 = st.columns(4)
                        r1.metric("Package ID", data["package_id"])
                        r2.metric("Assigned Stop", data["node"])
                        r3.metric("Priority", ui.priority_label(data["priority"]))
                        r4.metric("Status", data["status"])
                        st.markdown(
                            f"**Customer:** {html.escape(data['customer_name'])} &nbsp;|&nbsp; "
                            f"**Deadline:** `{ui.format_deadline(data['deadline'])}` &nbsp;|&nbsp; "
                            f"**Coordinates:** `{data['latitude']:.4f}, {data['longitude']:.4f}`  \n"
                            f"**Address:** {html.escape(data['address'])}",
                            unsafe_allow_html=True,
                        )
                        st.button(
                            f"Plan route for {data['package_id']} →",
                            key=f"add_jump_{data['package_id']}",
                            on_click=jump_to_route_planner,
                            args=(data["package_id"],),
                        )
                else:
                    st.error(f"Could not add package: {ui.error_text(data)}")

        with st.expander("Known delivery addresses & stop mapping"):
            st.dataframe(
                [
                    {
                        "Address": a["address"],
                        "Graph Stop": a["node"],
                        "Latitude": round(a["latitude"], 4),
                        "Longitude": round(a["longitude"], 4),
                    }
                    for a in addresses
                ],
                width="stretch",
                hide_index=True,
            )

    with tab_csv:
        st.write("Upload a CSV file with columns: `" + "`, `".join(ui.CSV_COLUMNS) + "`.")
        st.download_button(
            "Download sample CSV",
            ui.SAMPLE_CSV,
            file_name="packages_sample.csv",
            mime="text/csv",
        )
        upload = st.file_uploader("Choose CSV file", type=["csv"])
        if upload is not None:
            text = upload.getvalue().decode("utf-8-sig", errors="replace")
            rows, problems = ui.parse_package_csv(text)
            m1, m2 = st.columns(2)
            m1.metric("Valid rows parsed", len(rows))
            m2.metric("Format issues", len(problems))
            for problem in problems:
                st.warning(problem)
            if rows:
                st.dataframe(
                    [{c: r[c] for c in ui.CSV_COLUMNS} for r in rows],
                    width="stretch",
                    hide_index=True,
                )
                if st.button("Import packages", type="primary"):
                    with st.spinner("Importing packages..."):
                        results = ui.import_rows(client.request, rows)
                    added = sum(1 for r in results if r["Result"] == "Added")
                    if added == len(results):
                        st.success(f"All {added} package(s) added.")
                    else:
                        st.warning(f"{added} of {len(results)} package(s) added; see the details below.")
                    st.dataframe(results, width="stretch", hide_index=True)


# ---------- Package Management ----------

def page_package_management(client):
    page_header("Package Management", "Interactive manifest filtering, row inspection, status actions & CSV export")
    show_flash()

    c_sort, c_search = st.columns([1.2, 1.5])
    sort_label = c_sort.segmented_control(
        "Sort order",
        ["Insertion order", "Priority", "Deadline"],
        default="Insertion order",
        key="mgmt_sort_seg",
    )
    search_text = c_search.text_input("Filter manifest", placeholder="Search ID, customer, address, or stop...", key="mgmt_filter")
    sort_by = {"Priority": "priority", "Deadline": "deadline"}.get(sort_label)
    packages = ui.get_json(client, "/packages", params={"sort_by": sort_by} if sort_by else None)

    f_status, f_prio, f_sla = st.columns([1.6, 1.1, 0.9])
    wanted_statuses = f_status.pills(
        "Statuses",
        ui.STATUS_LIST,
        selection_mode="multi",
        default=ui.STATUS_LIST,
        key="mgmt_status_pills",
    )
    wanted_priorities = f_prio.pills(
        "Priorities",
        [1, 2, 3, 4, 5],
        selection_mode="multi",
        default=[1, 2, 3, 4, 5],
        format_func=lambda p: f"P{p}",
        key="mgmt_prio_pills",
    )
    sla_window = f_sla.selectbox("SLA filter", ["All", "Overdue", "Due < 24h", "On schedule"], key="mgmt_sla")

    shown = ui.filter_packages(
        packages,
        search_text=search_text,
        statuses=wanted_statuses or [],
        priorities=wanted_priorities or [],
    )
    if sla_window == "Overdue":
        shown = [p for p in shown if ui.deadline_urgency(p["deadline"], p["status"]) == "OVERDUE"]
    elif sla_window == "Due < 24h":
        shown = [p for p in shown if ui.deadline_urgency(p["deadline"], p["status"]) == "DUE_24H"]
    elif sla_window == "On schedule":
        shown = [p for p in shown if ui.deadline_urgency(p["deadline"], p["status"]) == "ON_TRACK"]

    head_left, head_right = st.columns([2.2, 1.0])
    head_left.subheader(f"Package manifest ({len(shown)} of {len(packages)}) — click any row to inspect")
    with head_right:
        st.download_button(
            "Export filtered CSV",
            ui.packages_to_csv(shown),
            file_name="packages_export.csv",
            mime="text/csv",
            disabled=not shown,
            width="stretch",
        )

    clicked_pkg_id = None
    if shown:
        manifest_event = st.dataframe(
            ui.package_rows(shown),
            width="stretch",
            hide_index=True,
            column_config=package_column_config(),
            on_select="rerun",
            selection_mode="single-row",
            key="mgmt_manifest_tbl",
        )
        sel_rows = manifest_event.selection.rows if manifest_event and manifest_event.selection else []
        if sel_rows:
            clicked_pkg_id = shown[sel_rows[0]]["package_id"]
    else:
        st.info("No packages match the selected filters.")
    st.caption("Equal priorities sort deterministically by earliest deadline, then package ID.")

    st.subheader("Shipment detail & status transitions")
    if not packages:
        st.info("No packages available yet. Add a package first.")
        return

    with st.container(border=True):
        d1, d2 = st.columns([1.0, 1.5])
        query = d1.text_input("Search by exact ID", key="search_id", placeholder="e.g. PKG001")
        by_id = {p["package_id"]: p for p in packages}
        all_ids = list(by_id)
        default_idx = all_ids.index(clicked_pkg_id) if clicked_pkg_id in by_id else 0
        selected_from_list = d2.selectbox(
            "Or choose from manifest",
            all_ids,
            index=default_idx,
            key="status_pkg",
            format_func=lambda pid: f"{pid} — {by_id[pid]['customer_name']} ({by_id[pid]['status']})",
        )

        pkg = None
        if query.strip():
            status_code, data = client.get(f"/packages/{quote(query.strip(), safe='')}")
            if status_code == 200:
                pkg = data
            else:
                st.error(ui.error_text(data))
        elif clicked_pkg_id and clicked_pkg_id in by_id:
            pkg = by_id[clicked_pkg_id]
        else:
            pkg = by_id[selected_from_list]

        if pkg is None:
            return

        chosen = pkg["package_id"]
        current = pkg["status"]
        has_route = bool(pkg.get("route_path"))

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Package ID", chosen)
        m2.metric("Assigned Stop", pkg["node"])
        m3.metric("Priority", ui.priority_label(pkg["priority"]))
        m4.metric("Distance", f"{pkg['route_distance']} km" if pkg["route_distance"] is not None else "Unrouted")

        driver_txt = html.escape(pkg.get("driver_name") or "Unassigned")
        vehicle_txt = html.escape(pkg.get("vehicle_id") or "—")
        st.markdown(
            f"**Customer:** {html.escape(pkg['customer_name'])} &nbsp;|&nbsp; "
            f"**Deadline:** `{ui.format_deadline(pkg['deadline'])}` &nbsp;|&nbsp; "
            f"**SLA:** {html.escape(ui.urgency_label(pkg['deadline'], current))}  \n"
            f"**Driver:** `{driver_txt}` &nbsp;|&nbsp; **Vehicle:** `{vehicle_txt}`  \n"
            f"**Address:** {html.escape(pkg['address'])} "
            f"(`{pkg['latitude']:.4f}, {pkg['longitude']:.4f}`)",
            unsafe_allow_html=True,
        )
        if pkg.get("route_path"):
            render_route_pills(pkg["route_path"])

        with st.expander("Assign Driver / Vehicle"):
            a1, a2, a3 = st.columns([1.3, 1.1, 0.9])
            drv_in = a1.text_input(
                "Driver name",
                value=pkg.get("driver_name") or "",
                placeholder="e.g. Ramesh Kumar",
                key=f"drv_in_{chosen}",
            )
            veh_in = a2.text_input(
                "Vehicle ID",
                value=pkg.get("vehicle_id") or "",
                placeholder="e.g. KA-01-DL-404",
                key=f"veh_in_{chosen}",
            )
            with a3:
                st.write("")
                st.write("")
                if st.button("Save assignment", key=f"save_assign_{chosen}", width="stretch"):
                    status_code, data = client.patch(
                        f"/packages/{quote(chosen, safe='')}/assign",
                        json={"driver_name": drv_in, "vehicle_id": veh_in},
                    )
                    if status_code == 200:
                        flash("success", f"Updated driver/vehicle assignment for {chosen}.")
                        st.rerun()
                    else:
                        st.error(ui.error_text(data))

        st.markdown("**Status Timeline (Allowed Next Steps)**")
        render_status_timeline(current, has_route)

        options = ui.next_statuses(current)
        action_bar = st.columns([1.2, 1.2, 1.0])
        if not has_route and current != "DELIVERED":
            if action_bar[0].button(f"Calculate route for {chosen} now", width="stretch"):
                with st.spinner(f"Calculating route for {chosen}..."):
                    expect_ok(*client.post(f"/packages/{quote(chosen, safe='')}/route"))
                flash("success", f"Route calculated for {chosen}.")
                st.rerun()
        action_bar[1].button(
            f"Open {chosen} in Route Planner →",
            key=f"mgmt_jump_{chosen}",
            width="stretch",
            on_click=jump_to_route_planner,
            args=(chosen,),
        )
        with action_bar[2]:
            del_confirm_key = f"confirm_del_{chosen}"
            if st.session_state.get(del_confirm_key):
                dc1, dc2 = st.columns(2)
                if dc1.button("Confirm", key=f"do_del_{chosen}", type="primary", width="stretch"):
                    st.session_state[del_confirm_key] = False
                    status_code, data = client.delete(f"/packages/{quote(chosen, safe='')}")
                    if status_code == 200:
                        flash("info", f"Package {chosen} deleted.")
                        st.rerun()
                    else:
                        st.error(ui.error_text(data))
                if dc2.button("Cancel", key=f"cancel_del_{chosen}", width="stretch"):
                    st.session_state[del_confirm_key] = False
                    st.rerun()
            else:
                if st.button("Delete package", key=f"ask_del_{chosen}", width="stretch"):
                    st.session_state[del_confirm_key] = True
                    st.rerun()

        if not options:
            st.info("DELIVERED is final: its status can no longer be changed.")
            return

        if not has_route and "DELIVERED" in options:
            st.warning("A route must be calculated before marking this package DELIVERED.")

        st.markdown("**One-click status transitions:**")
        trans_cols = st.columns(len(options))
        for idx, nxt in enumerate(options):
            disabled = nxt == "DELIVERED" and not has_route
            if trans_cols[idx].button(
                f"→ {nxt}",
                key=f"mgmt_quick_{chosen}_{nxt}",
                type="primary" if nxt == "DELIVERED" else "secondary",
                disabled=disabled,
                width="stretch",
            ):
                body = {"status": nxt}
                if nxt == "IN_TRANSIT":
                    body["driver_name"] = drv_in
                    body["vehicle_id"] = veh_in
                status_code, data = client.patch(
                    f"/packages/{quote(chosen, safe='')}/status",
                    json=body,
                )
                if status_code == 200:
                    flash("success", f"{chosen}: {current} → {nxt}")
                    st.rerun()
                else:
                    st.error(ui.error_text(data))


# ---------- Route Planner ----------

def _apply_road_updates(client, to_block, to_open, chosen, current_route):
    if current_route is not None:
        st.session_state.setdefault("route_before_change", {})[chosen] = current_route
    recalculations = 0
    with st.spinner("Updating road network and recalculating affected routes..."):
        for road, endpoint in (
            [(r, "/roads/block") for r in to_block]
            + [(r, "/roads/unblock") for r in to_open]
        ):
            data = expect_ok(*client.post(endpoint, json={"a": road["a"], "b": road["b"]}))
            recalculations += data["routes_recalculated"]
    flash(
        "success",
        f"Blocked {len(to_block)} road(s), reopened {len(to_open)}. "
        f"Stored routes recalculated: {recalculations}.",
    )
    st.rerun()


def _render_single_route_tab(client, packages, by_id, pkg_ids, roads, locations):
    if st.session_state.get("route_pkg_select") not in by_id:
        st.session_state["route_pkg_select"] = pkg_ids[0]

    sel_col, btn_col = st.columns([2.2, 1.0])
    chosen = sel_col.selectbox(
        "Select a package",
        pkg_ids,
        key="route_pkg_select",
        format_func=lambda i: (
            f"{i} — {by_id[i]['customer_name']} ({by_id[i]['node']} · "
            f"{ui.priority_label(by_id[i]['priority'])} · {by_id[i]['status']})"
        ),
    )
    package = by_id[chosen]

    quoted = quote(chosen, safe="")
    route = None
    with btn_col:
        st.write("")
        st.write("")
        clicked_calc = st.button("Calculate shortest route", type="primary", width="stretch")

    if clicked_calc:
        prev_status, prev_data = client.get(f"/packages/{quoted}/route")
        if prev_status == 200:
            st.session_state.setdefault("route_before_change", {})[chosen] = prev_data
        with st.spinner("Computing shortest route with Dijkstra..."):
            route = expect_ok(*client.post(f"/packages/{quoted}/route"))
    else:
        status, data = client.get(f"/packages/{quoted}/route")
        if status == 200:
            route = data
        elif status != 404:
            raise ui.ApiError(ui.error_text(data))

    before_map = st.session_state.get("route_before_change", {})
    before_snapshot = before_map.get(chosen)
    comparison = ui.compare_route_change(before_snapshot, route) if (before_snapshot and route) else None

    # Map-first layout: primary focus on the interactive map & network graph
    map_col, ctrl_col = st.columns([1.55, 1.0], gap="large")

    with map_col:
        blocked_pairs = [(r["a"], r["b"]) for r in roads if r["blocked"]]
        path = route["path"] if route and route["reachable"] else None

        tab_interactive, tab_static, tab_folium = st.tabs(
            ["Interactive Network Map", "Matplotlib Diagram", "Folium Street Map"]
        )
        with tab_interactive:
            interactive_html = ui.build_interactive_network_html(
                locations, roads, path=path, destination=package["node"]
            )
            render_html_frame(interactive_html, height=560)

        with tab_static:
            st.pyplot(draw_graph(blocked=blocked_pairs, path=path), width="stretch")

        with tab_folium:
            folium_html = ui.build_route_map_html(locations, roads, path or [])
            if folium_html:
                render_html_frame(folium_html, height=520)
            else:
                st.info("Optional `folium` package is not installed. Use the Interactive Network Map tab or install `folium`.")

        if comparison and comparison["changed"]:
            with st.container(border=True):
                st.subheader("Before vs. After Road-Change Comparison")
                d1, d2, d3 = st.columns(3)
                d1.metric(
                    "Before",
                    f"{comparison['before_km']} km" if comparison["before_km"] is not None else "Unreachable",
                )
                d2.metric(
                    "After",
                    f"{comparison['after_km']} km" if comparison["after_km"] is not None else "Unreachable",
                    f"{comparison['delta_km']:+g} km" if comparison["delta_km"] is not None else None,
                    delta_color="inverse",
                )
                d3.metric("Impact", "Changed", comparison["summary"])
                st.caption(
                    f"Previous: `{ui.format_route_path(comparison['before_path'])}`  |  "
                    f"Current: `{ui.format_route_path(comparison['after_path'])}`"
                )

    with ctrl_col:
        with st.container(border=True):
            c1, c2 = st.columns(2)
            c1.metric("Origin", "Hub")
            c2.metric("Destination", package["node"])
            st.markdown(
                f"**Customer:** {html.escape(package['customer_name'])} &nbsp;|&nbsp; "
                f"{ui.status_badge_html(package['status'])}  \n"
                f"**Address:** {html.escape(package['address'])}",
                unsafe_allow_html=True,
            )

        if route is None:
            st.info("No route calculated yet for this package. Click **Calculate shortest route** above.")
        elif route["reachable"]:
            st.success(route["message"])
            m1, m2 = st.columns(2)
            m1.metric("Total distance", f"{route['distance_km']} km")
            m2.metric("Roads used", max(len(route["path"]) - 1, 0))
            render_route_pills(route["path"])
            if len(route["path"]) > 1:
                st.dataframe(ui.route_legs(route["path"], roads), width="stretch", hide_index=True)
        else:
            st.warning(route["message"] + " Reopen a road below or choose another package.")

        if package["status"] in ("IN_TRANSIT", "DELIVERED", "FAILED"):
            st.caption(
                f"Note: packages in **{package['status']}** status keep their stored route when roads change."
            )

        with st.container(border=True):
            st.subheader("Blocked-road simulation")
            st.caption("Quick scenarios:")
            sc1, sc2 = st.columns(2)
            if sc1.button("Detour demo (CM–TP)", width="stretch", help="Block Central Market ↔ Tech Park"):
                _apply_road_updates(client, [{"a": "Central Market", "b": "Tech Park"}], [], chosen, route)
            if sc2.button("Isolate Airport", width="stretch", help="Block both roads to Airport Road"):
                _apply_road_updates(
                    client,
                    [{"a": "Tech Park", "b": "Airport Road"}, {"a": "University", "b": "Airport Road"}],
                    [],
                    chosen,
                    route,
                )

            labels = {ui.road_label(r): r for r in roads}
            currently_blocked = [label for label, r in labels.items() if r["blocked"]]
            selected = st.multiselect("Blocked roads", list(labels), default=currently_blocked)
            b1, b2 = st.columns(2)
            if b1.button("Apply road changes", width="stretch"):
                to_block = [labels[l] for l in selected if l not in currently_blocked]
                to_open = [labels[l] for l in currently_blocked if l not in selected]
                if not to_block and not to_open:
                    st.info("No changes to apply.")
                else:
                    _apply_road_updates(client, to_block, to_open, chosen, route)
            if b2.button("Reopen all roads", width="stretch", disabled=not currently_blocked):
                _apply_road_updates(client, [], [labels[l] for l in currently_blocked], chosen, route)

            with st.expander(f"Individual road switches ({len(roads)} roads)"):
                for r in roads:
                    r_col1, r_col2 = st.columns([2.2, 1.0])
                    r_col1.write(f"**{r['a']} ↔ {r['b']}** ({r['distance_km']:g} km)")
                    if r["blocked"]:
                        if r_col2.button("Reopen", key=f"open_{r['a']}_{r['b']}", width="stretch"):
                            _apply_road_updates(client, [], [r], chosen, route)
                    else:
                        if r_col2.button("Block", key=f"blk_{r['a']}_{r['b']}", width="stretch"):
                            _apply_road_updates(client, [r], [], chosen, route)


def _render_batch_tour_tab(client, packages, by_id, roads, locations):
    st.write("Plan a single multi-stop delivery trip from **Hub** across multiple open packages using optimal TSP ordering over Dijkstra road distances.")
    open_ids = [p["package_id"] for p in packages if p["status"] != "DELIVERED"]
    pending_ids = [p["package_id"] for p in packages if p["status"] == "PENDING"]
    if not open_ids:
        st.info("No open packages to batch. Add or reopen packages first.")
        return

    sel_col, btn_col = st.columns([2.2, 1.0])
    chosen_ids = sel_col.multiselect(
        "Packages to include in batch tour",
        open_ids,
        default=pending_ids[:5] if pending_ids else open_ids[:3],
        format_func=lambda pid: f"{pid} — {by_id[pid]['node']} (P{by_id[pid]['priority']})",
        key="batch_pkg_ids",
    )
    with btn_col:
        st.write("")
        st.write("")
        run_batch = st.button("Optimize Multi-Stop Tour", type="primary", width="stretch", disabled=not chosen_ids)

    if run_batch:
        with st.spinner("Optimizing multi-stop tour..."):
            tour = expect_ok(*client.post("/routes/batch", json={"package_ids": chosen_ids}))
        st.session_state["last_batch_tour"] = tour

    tour = st.session_state.get("last_batch_tour")
    if not tour:
        st.info("Select packages and click **Optimize Multi-Stop Tour** to compute the optimal stop order.")
        return

    if tour["unreachable_stops"]:
        st.warning("Unreachable stops skipped (roads blocked): " + ", ".join(tour["unreachable_stops"]))
    st.success(tour["message"])

    k1, k2, k3 = st.columns(3)
    k1.metric("Stops Visited", len(tour["stop_order"]))
    k2.metric("Total Tour Distance", f"{tour['total_distance_km']} km")
    k3.metric("Packages Covered", len(tour["package_ids"]))

    if tour["stop_order"]:
        render_route_pills([tour["source"]] + tour["stop_order"])

    map_col, leg_col = st.columns([1.45, 1.0], gap="large")
    blocked_pairs = [(r["a"], r["b"]) for r in roads if r["blocked"]]
    with map_col:
        t_int, t_stat, t_fol = st.tabs(["Interactive Tour Map", "Matplotlib Tour", "Folium Tour"])
        with t_int:
            render_html_frame(
                ui.build_interactive_network_html(locations, roads, path=tour["full_path"]),
                height=520,
            )
        with t_stat:
            st.pyplot(draw_graph(blocked=blocked_pairs, path=tour["full_path"]), width="stretch")
        with t_fol:
            fol_html = ui.build_route_map_html(locations, roads, tour["full_path"])
            if fol_html:
                render_html_frame(fol_html, height=500)
            else:
                st.info("Install `folium` for street-tile tour maps.")
    with leg_col:
        st.subheader("Tour Legs")
        if tour["legs"]:
            st.dataframe(ui.format_batch_legs(tour["legs"]), width="stretch", hide_index=True)
        else:
            st.info("No tour legs (destination is Hub or unreachable).")


def page_route_planner(client):
    page_header("Route Planner", "Interactive network map, Dijkstra shortest paths & multi-stop batch tour optimizer")
    show_flash()
    packages = ui.get_json(client, "/packages", params={"sort_by": "priority"})
    if not packages:
        st.info("There are no packages yet. Add one on the 'Add Package' page.")
        return

    by_id = {p["package_id"]: p for p in packages}
    pkg_ids = list(by_id)
    roads = ui.get_json(client, "/roads")
    locations = ui.get_json(client, "/locations")

    tab_single, tab_batch = st.tabs(["Single-Package Route", "Multi-Stop Batch Tour (TSP)"])
    with tab_single:
        _render_single_route_tab(client, packages, by_id, pkg_ids, roads, locations)
    with tab_batch:
        _render_batch_tour_tab(client, packages, by_id, roads, locations)


# ---------- Testing ----------

def page_testing(client):
    page_header("Verification & Testing", "Run the 7 required end-to-end cases live or execute the pytest suite")
    tab_live, tab_pytest = st.tabs(["Live demonstration (7 required cases)", "Automated tests (pytest)"])

    with tab_live:
        st.write("Runs the seven required test cases sequentially over HTTP against the running API:")
        col_a, col_b = st.columns(2)
        items = list(ui.CASE_TITLES.items())
        for number, title in items[:4]:
            col_a.markdown(f"**{number}.** {title}")
        for number, title in items[4:]:
            col_b.markdown(f"**{number}.** {title}")

        st.warning("This resets all packages and blocked roads to the sample data before and after the run.")
        if st.button("Run the 7 required test cases", type="primary"):
            with st.spinner("Running test cases against live API..."):
                results = ui.run_live_cases(client.request)
            passed = sum(1 for r in results if r["Result"] == "PASS")
            failed = len(results) - passed
            k1, k2, k3 = st.columns(3)
            k1.metric("Total Cases", len(results))
            k2.metric("Passed", passed)
            k3.metric("Failed", failed)
            if passed == len(results):
                st.success(f"All {passed} test cases passed.")
            else:
                st.error(f"{passed} of {len(results)} test cases passed.")
            st.dataframe(results, width="stretch", hide_index=True)

            st.subheader("Expandable case diagnostics")
            for r in results:
                icon = "✅" if r["Result"] == "PASS" else "❌"
                with st.expander(f"{icon} Case {r['Case']}: {r['Test']} — {r['Result']}"):
                    st.write(r["Detail"])

    with tab_pytest:
        st.write("Runs the full pytest suite in an isolated temporary database so your live data is untouched.")
        if st.button("Run pytest", type="primary"):
            with st.spinner("Running pytest..."):
                report = ui.run_pytest(PROJECT_DIR)
            counts = ui.count_outcomes(report["tests"])
            summary = (
                f"{counts['PASSED']} passed, {counts['FAILED']} failed, "
                f"{counts['ERROR']} errors, {counts['SKIPPED']} skipped"
            )
            k1, k2, k3, k4 = st.columns(4)
            k1.metric("Passed", counts["PASSED"])
            k2.metric("Failed", counts["FAILED"])
            k3.metric("Errors", counts["ERROR"])
            k4.metric("Skipped", counts["SKIPPED"])

            if not report["tests"]:
                st.error("pytest produced no results. Output below.")
            elif counts["FAILED"] or counts["ERROR"]:
                st.error(summary)
            else:
                st.success(summary)
            if counts["SKIPPED"]:
                st.info("Skipped tests need optional packages that are not installed (see details below).")
            if report["tests"]:
                st.subheader("Required test cases")
                st.dataframe(ui.required_case_summary(report["tests"]), width="stretch", hide_index=True)

                st.subheader("Results by test file")
                for group in ui.group_tests_by_file(report["tests"]):
                    badge = "✅" if (group["failed"] == 0 and group["error"] == 0) else "❌"
                    title = (
                        f"{badge} {group['file']}.py — "
                        f"{group['passed']}/{group['total']} passed"
                        + (f", {group['skipped']} skipped" if group["skipped"] else "")
                    )
                    with st.expander(title):
                        st.dataframe(
                            [
                                {
                                    "Test": t["name"],
                                    "Result": t["outcome"],
                                    "Seconds": round(t["seconds"], 3),
                                    "Detail": t["message"],
                                }
                                for t in group["tests"]
                            ],
                            width="stretch",
                            hide_index=True,
                        )
            with st.expander("Raw pytest output"):
                st.code(report["output"] or "(no output)")


PAGES = {
    "Dashboard": page_dashboard,
    "Add Package": page_add_package,
    "Package Management": page_package_management,
    "Route Planner": page_route_planner,
    "Testing": page_testing,
}


def render_sidebar(client, is_online, health_msg):
    st.sidebar.markdown(
        "<div class='sidebar-brand'>"
        "<div class='sidebar-brand-title'>🚚 Mini Delivery Planner</div>"
        "<div class='sidebar-brand-sub'>Logistics Operations Console</div>"
        "</div>",
        unsafe_allow_html=True,
    )
    page = st.sidebar.radio("Go to", list(PAGES), key="nav_page")
    st.sidebar.divider()
    if is_online:
        st.sidebar.markdown("<div class='conn-pill conn-online'>● API Connected</div>", unsafe_allow_html=True)
    else:
        st.sidebar.markdown("<div class='conn-pill conn-offline'>● API Offline</div>", unsafe_allow_html=True)
    st.sidebar.caption(f"Endpoint: `{client.base_url}` ({health_msg})")

    # Two-step confirmation before destructive demo reset
    if st.session_state.get("confirm_demo_reset"):
        st.sidebar.warning("This deletes all added packages and reopens all roads.")
        c1, c2 = st.sidebar.columns(2)
        if c1.button("Confirm reset", type="primary", width="stretch", disabled=not is_online):
            status, data = client.post("/demo/reset")
            st.session_state["confirm_demo_reset"] = False
            st.session_state.pop("route_before_change", None)
            if status == 200:
                flash("info", f"Demo reset complete ({data.get('packages_loaded', 0)} sample packages loaded).")
                st.rerun()
            else:
                st.sidebar.error(ui.error_text(data))
        if c2.button("Cancel", width="stretch"):
            st.session_state["confirm_demo_reset"] = False
            st.rerun()
    else:
        if st.sidebar.button(
            "Reset demo data",
            width="stretch",
            disabled=not is_online,
            help="Restore the 5 sample packages and unblock all roads.",
        ):
            st.session_state["confirm_demo_reset"] = True
            st.rerun()
    return page


def main():
    st.set_page_config(page_title="Delivery Route Planner", page_icon="🚚", layout="wide")
    inject_styles()
    client = get_client()
    is_online, health_msg = ui.check_api_health(client)
    try:
        page = render_sidebar(client, is_online, health_msg)
        if not is_online:
            render_offline_panel(client, health_msg)
            return
        PAGES[page](client)
    except ui.ApiUnavailable as exc:
        render_offline_panel(client, str(exc))
    except ui.ApiError as exc:
        st.error(str(exc))


if __name__ == "__main__":
    main()
