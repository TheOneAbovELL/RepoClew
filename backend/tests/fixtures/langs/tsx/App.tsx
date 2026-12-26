import { Badge } from "./Badge";

export const App = ({ items }: { items: string[] }) => {
  return <main>{items.map((i) => <Badge key={i} label={i} />)}</main>;
};
