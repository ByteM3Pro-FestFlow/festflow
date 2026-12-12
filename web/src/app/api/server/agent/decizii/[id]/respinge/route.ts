import { comandaDecizie } from "../../../comun";

/** Comanda omului pe o decizie; vezi `comandaDecizie`. */
export const POST = (cerere: Request, { params }: RouteContext<"/api/server/agent/decizii/[id]/respinge">) => comandaDecizie(cerere, params, "respinge");
