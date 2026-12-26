import { Badge } from "./Badge";

export default function App({ items }) {
  return <main>{items.map((i) => <Badge key={i} label={i} />)}</main>;
}
