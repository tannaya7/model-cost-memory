/** `node --import tokenheron/register app.js`: records every AI call with no change to the app. */
import { instrument } from "./auto.js";

await instrument();
