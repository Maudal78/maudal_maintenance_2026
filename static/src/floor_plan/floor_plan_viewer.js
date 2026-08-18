/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardActionServiceProps } from "@web/webclient/actions/action_service";

export class FloorPlanViewer extends Component {
    static template = "maudal_maintenance_industry.FloorPlanViewer";
    static props = { ...standardActionServiceProps };

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.state = useState({
            loading: true,
            plan: null,
            error: null,
        });
        onWillStart(async () => {
            const planId =
                this.props.action?.params?.plan_id ||
                this.props.action?.context?.plan_id;
            if (!planId) {
                this.state.error = "Nessuna planimetria selezionata.";
                this.state.loading = false;
                return;
            }
            try {
                const data = await this.orm.call(
                    "equipment.floor.plan",
                    "get_viewer_data",
                    [planId]
                );
                this.state.plan = data;
            } catch (e) {
                this.state.error = e.message || String(e);
            }
            this.state.loading = false;
        });
    }

    hotspotStyle(h) {
        return `left:${h.pos_x}%;top:${h.pos_y}%;width:${h.width}%;height:${h.height}%;`;
    }

    async onHotspotClick(h) {
        const action = await this.orm.call(
            "maintenance.equipment",
            "action_open_asset_quick_menu",
            [h.equipment_id]
        );
        if (action) {
            await this.action.doAction(action);
        }
    }
}

registry.category("actions").add("maudal_wbs_floor_plan_viewer", FloorPlanViewer);
