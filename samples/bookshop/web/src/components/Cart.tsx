import { useState } from "react";
import { submitOrder, type CartLine } from "../api";

interface CartProps {
  lines: CartLine[];
  onOrdered: () => void;
}

export function Cart({ lines, onOrdered }: CartProps) {
  const [message, setMessage] = useState("");

  async function handleCheckout() {
    try {
      const token = localStorage.getItem("token") ?? "";
      const order = await submitOrder(lines, "tok_visa", token);
      setMessage(`Order ${order.id} placed`);
      onOrdered();
    } catch {
      setMessage("Something went wrong. Please try again.");
    }
  }

  return (
    <aside className="cart">
      {lines.map((line) => (
        <p key={line.book.id}>
          {line.quantity} Ã— {line.book.title}
        </p>
      ))}
      <button onClick={handleCheckout} disabled={lines.length === 0}>
        Check out
      </button>
      <p>{message}</p>
    </aside>
  );
}
