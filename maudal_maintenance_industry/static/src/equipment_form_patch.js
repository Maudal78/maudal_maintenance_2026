/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { FormController } from "@web/views/form/form_controller";

patch(FormController.prototype, {
    /**
     * Dopo il salvataggio di una nuova attrezzatura, se la categoria ha una
     * struttura organi apre il wizard per scegliere quali figli generare.
     */
    async save(params) {
        const isNew = this.model.root.isNew;
        const resModel = this.props.resModel;
        const saved = await super.save(params);
        if (saved && isNew && resModel === "maintenance.equipment" && this.model.root.resId) {
            await this._askGenerateChildren(this.model.root.resId);
        }
        return saved;
    },

    async _askGenerateChildren(equipmentId) {
        const action = await this.env.services.orm.call(
            "maintenance.equipment",
            "action_ask_generate_default_children",
            [equipmentId]
        );
        if (!action || !action.type) {
            return;
        }
        // Odoo 19: doAction richiede action.views
        if (action.type === "ir.actions.act_window" && !action.views) {
            const modes = (action.view_mode || "form").split(",");
            action.views = modes.map((mode) => [false, mode.trim()]);
        }
        await this.env.services.action.doAction(action);
    },
});
