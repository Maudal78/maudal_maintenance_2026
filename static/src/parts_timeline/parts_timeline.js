/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardActionServiceProps } from "@web/webclient/actions/action_service";

const PALETTE = [
    "#0f766e", "#b45309", "#1d4ed8", "#be123c",
    "#047857", "#7c3aed", "#0369a1", "#c2410c",
];

function colorForProduct(productId) {
    return PALETTE[Math.abs(productId || 0) % PALETTE.length];
}

function formatDate(iso) {
    if (!iso) {
        return "";
    }
    const normalized = iso.includes("T") ? iso : iso.replace(" ", "T");
    const d = new Date(normalized);
    if (Number.isNaN(d.getTime())) {
        return iso;
    }
    return d.toLocaleString();
}

export class PartsTimelineAction extends Component {
    static template = "maudal_maintenance_industry.PartsTimelineAction";
    static props = { ...standardActionServiceProps };

    setup() {
        this.orm = useService("orm");
        this.actionService = useService("action");
        this.notification = useService("notification");

        const params = this.props.action.params || {};
        this.state = useState({
            equipmentId: params.equipment_id,
            scale: "linear",
            includeChildren: true,
            loading: true,
            data: {
                equipment: {},
                events: [],
                lanes: [],
                message: false,
            },
            selectedEventId: null,
        });

        onWillStart(async () => {
            await this.loadData();
        });
    }

    get title() {
        const eq = this.state.data.equipment || {};
        return eq.complete_name || eq.name || "Timeline Ricambi";
    }

    get axisTicks() {
        const data = this.state.data;
        const events = data.events || [];
        if (!events.length) {
            return [];
        }
        const tMin = data.t_min;
        const tMax = data.t_max;
        const count = 6;
        const ticks = [];
        for (let i = 0; i < count; i++) {
            const ratio = i / (count - 1);
            let ts;
            if (this.state.scale === "logarithmic") {
                const span = Math.log1p(tMax - tMin);
                ts = tMin + Math.expm1(ratio * span);
            } else {
                ts = tMin + ratio * (tMax - tMin);
            }
            const iso = new Date(ts * 1000).toISOString().slice(0, 19).replace("T", " ");
            ticks.push({
                position: ratio,
                label: formatDate(iso),
            });
        }
        return ticks;
    }

    eventsForLane(lane) {
        const ids = new Set(lane.event_ids || []);
        return (this.state.data.events || []).filter((ev) => ids.has(ev.id));
    }

    markerStyle(event) {
        return `left:${(event.position || 0) * 100}%;background-color:${colorForProduct(event.product_id)};border-color:${event.state === "done" ? "#14532d" : "#92400e"};`;
    }

    laneColor(lane) {
        return colorForProduct(lane.product_id);
    }

    async loadData() {
        if (!this.state.equipmentId) {
            this.state.loading = false;
            this.state.data.message = "Nessuna attrezzatura selezionata.";
            return;
        }
        this.state.loading = true;
        try {
            const data = await this.orm.call(
                "maintenance.equipment",
                "get_parts_timeline_data",
                [this.state.equipmentId],
                {
                    scale: this.state.scale,
                    include_children: this.state.includeChildren,
                }
            );
            this.state.data = data;
            this.state.selectedEventId = null;
        } catch (error) {
            this.notification.add(error.message || String(error), { type: "danger" });
            this.state.data.message = "Errore nel caricamento della timeline.";
        } finally {
            this.state.loading = false;
        }
    }

    async onScaleChange(ev) {
        this.state.scale = ev.target.value;
        await this.loadData();
    }

    async onChildrenToggle(ev) {
        this.state.includeChildren = Boolean(ev.target.checked);
        await this.loadData();
    }

    onSelectEvent(ev) {
        const id = Number(ev.currentTarget.dataset.eventId);
        this.state.selectedEventId = id;
    }

    get selectedEvent() {
        return (this.state.data.events || []).find((e) => e.id === this.state.selectedEventId) || null;
    }

    async openSpare() {
        const event = this.selectedEvent;
        if (!event) {
            return;
        }
        await this.actionService.doAction({
            type: "ir.actions.act_window",
            res_model: "maintenance.spare.part",
            res_id: event.id,
            views: [[false, "form"]],
            target: "new",
        });
    }

    async openRequest() {
        const event = this.selectedEvent;
        if (!event || !event.request_id) {
            return;
        }
        await this.actionService.doAction({
            type: "ir.actions.act_window",
            res_model: "maintenance.request",
            res_id: event.request_id,
            views: [[false, "form"]],
            target: "current",
        });
    }
}

registry.category("actions").add("maudal_maintenance_industry_parts_timeline", PartsTimelineAction);
