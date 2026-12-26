import { createLucideIcon, type IconNode } from "lucide-react";

/* The places of the application, drawn as thread and knots in the stroke of the other icons, so that both sit side by side. */

const paths = (...all: string[]): IconNode => all.map((d, i) => ["path", { d, key: `p${i}` }]);
const knots = (...all: [cx: number, cy: number, r: number][]): IconNode => all.map(([cx, cy, r], i) => ["circle", { cx: String(cx), cy: String(cy), r: String(r), key: `c${i}` }]);

/** Projects: the ball of thread itself. */
export const ClewIcon = createLucideIcon("clew", [...knots([10, 10, 7.5]), ...paths("M4.6 15.2C5.6 9.7 10 6.3 16.6 7.2M9.6 17.4c.8-4 3.6-6.3 7.9-6.2M4.3 6.2c3.8 1 8 5 9.6 9.2", "M15.5 15.8c1.2 2.8 2.6 4.7 5.5 4.7")]);

/** A project: repositories tied to one another. */
export const TiedIcon = createLucideIcon("tied", [...knots([5.5, 6, 2.5], [18.5, 7.5, 2.5], [10, 18, 2.5]), ...paths("M8 5.8c3-.6 4.8 2.4 8 1.7", "M17.8 9.9c-.6 3.8-2.8 3.2-5.8 6.1", "M8.5 16C6.6 13.7 7.7 11 5.5 8.5")]);

/** Overview: one screen with the whole repository on it. */
export const OverviewIcon = createLucideIcon("overview", [["rect", { x: "3", y: "4", width: "18", height: "16", rx: "2.5", key: "r" }], ...paths("M3 9h18M9 9v11", "M12.5 13.5h5M12.5 16.5h3")]);

/** Code: brackets, and a thread running between them. */
export const CodeIcon = createLucideIcon("code-thread", paths("m7 7-5 5 5 5", "m17 7 5 5-5 5", "M13.5 4.5c-2.2 2.7 1 4.8-1 7.5s1.2 4.8-1 7.5"));

/** Architecture: parts, and what runs from one to the others. */
export const PartsIcon = createLucideIcon("parts", [["rect", { x: "8.5", y: "2.5", width: "7", height: "6", rx: "1.5", key: "a" }], ["rect", { x: "2.5", y: "15.5", width: "7", height: "6", rx: "1.5", key: "b" }], ["rect", { x: "14.5", y: "15.5", width: "7", height: "6", rx: "1.5", key: "c" }], ...paths("M12 8.5c0 4-6 2.5-6 7", "M12 8.5c0 4 6 2.5 6 7")]);

/** Learn: a way with knots to hold on to. */
export const PathIcon = createLucideIcon("path-thread", [...knots([5, 19, 2.2], [19, 5, 2.2]), ...paths("M7.2 19c6 0 9.8-.8 9.8-3.8 0-3.2-10-2.6-10-6.2C7 6 10.8 5 16.8 5"), ["circle", { cx: "12", cy: "12.2", r: ".9", fill: "currentColor", key: "m" }]]);

/** Documents: a page with a ribbon to mark the place. */
export const PageIcon = createLucideIcon("page-ribbon", [["rect", { x: "4.5", y: "3", width: "15", height: "18", rx: "1.5", key: "r" }], ...paths("M8.5 8h7M8.5 12h7M8.5 16h4", "M15.5 3v2.5")]);
