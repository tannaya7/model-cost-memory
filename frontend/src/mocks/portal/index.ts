/** Every mock answer of the company portal. Each lane adds its own file (tree.ts, breakdown.ts, ...) and one line here. */
import { homeHandlers } from "./home";
import { treeHandlers } from "./tree";
import { breakdownHandlers } from "./breakdown";
import { advisorLaneHandlers } from "./advisor";
import { lane3dHandlers } from "./wizard";
import { meHandlers } from "./me";
import { managerHandlers } from "./manager";
import { settingsHandlers } from "./settings";
import { alertsHandlers } from "./alerts";
import { exportsHandlers } from "./exports";
import { demoHandlers } from "./demo";

export const portalHandlers = [...homeHandlers, ...treeHandlers, ...breakdownHandlers, ...advisorLaneHandlers, ...lane3dHandlers, ...meHandlers, ...managerHandlers, ...settingsHandlers, ...alertsHandlers, ...exportsHandlers, ...demoHandlers];
