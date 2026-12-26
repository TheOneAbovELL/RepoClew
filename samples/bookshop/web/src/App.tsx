import { useState } from "react";
import { BookList } from "./components/BookList";
import { Cart } from "./components/Cart";
import type { Book, CartLine } from "./api";

export function App() {
  const [lines, setLines] = useState<CartLine[]>([]);

  function addToCart(book: Book) {
    const existing = lines.find((line) => line.book.id === book.id);
    if (existing) {
      setLines(lines.map((line) => (line === existing ? { ...line, quantity: line.quantity + 1 } : line)));
    } else {
      setLines([...lines, { book, quantity: 1 }]);
    }
  }

  return (
    <main>
      <h1>Bookshop</h1>
      <BookList onAdd={addToCart} />
      <Cart lines={lines} onOrdered={() => setLines([])} />
    </main>
  );
}
