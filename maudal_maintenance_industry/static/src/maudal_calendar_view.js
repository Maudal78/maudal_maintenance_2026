/** @odoo-module **/

import { registry } from "@web/core/registry";
import { calendarView } from "@web/views/calendar/calendar_view";
import { CalendarController } from "@web/views/calendar/calendar_controller";
import { CalendarCommonRenderer } from "@web/views/calendar/calendar_common/calendar_common_renderer";
import { CalendarRenderer } from "@web/views/calendar/calendar_renderer";

export class MaudalMaintenanceCalendarController extends CalendarController {
    static template = "maudal_maintenance_industry.CalendarController";
}

/**
 * Forza il colore hex dello stato sull'evento FullCalendar
 * (Odoo 19 usa CSS variables; le stringhe hex vanno applicate anche a .fc-bg).
 */
export class MaudalMaintenanceCalendarCommonRenderer extends CalendarCommonRenderer {
    onEventDidMount(info) {
        super.onEventDidMount(info);
        const { el, event } = info;
        const record = this.props.model.records[event.id];
        if (!record) {
            return;
        }
        const hex = record.rawRecord.state_color_hex || record.colorIndex;
        if (typeof hex === "string" && hex.startsWith("#")) {
            el.style.setProperty("--fc-event-bg-color", hex);
            el.style.setProperty("--o-event-bg", hex);
            el.style.backgroundColor = hex;
            el.style.borderColor = hex;
            const bg = el.querySelector(".fc-bg");
            if (bg) {
                bg.style.backgroundColor = hex;
            }
            // punto mese
            const dot = el.querySelector(".fc-daygrid-event-dot");
            if (dot) {
                dot.style.borderColor = hex;
                dot.style.backgroundColor = hex;
            }
        }
    }
}

export class MaudalMaintenanceCalendarRenderer extends CalendarRenderer {
    static components = {
        ...CalendarRenderer.components,
        day: MaudalMaintenanceCalendarCommonRenderer,
        week: MaudalMaintenanceCalendarCommonRenderer,
        month: MaudalMaintenanceCalendarCommonRenderer,
    };
}

export const maudalMaintenanceCalendarView = {
    ...calendarView,
    Controller: MaudalMaintenanceCalendarController,
    Renderer: MaudalMaintenanceCalendarRenderer,
};

registry.category("views").add("maudal_maintenance_calendar", maudalMaintenanceCalendarView);
