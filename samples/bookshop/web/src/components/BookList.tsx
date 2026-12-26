import { useEffect, useState } from "react";
import { fetchBooks, type Book } from "../api";

interface BookListProps {
  onAdd: (book: Book) => void;
}

export function BookList({ onAdd }: BookListProps) {
  const [books, setBooks] = useState<Book[]>([]);
  const [search, setSearch] = useState("");

  useEffect(() => {
    fetchBooks(search).then(setBooks);
  }, [search]);

  return (
    <section>
      <input value={search} onChange={(event) => setSearch(event.target.value)} />
      <ul>
        {books.map((book) => (
          <li key={book.id}>
            {book.title} by {book.author}
            <button onClick={() => onAdd(book)}>Add to cart</button>
          </li>
        ))}
      </ul>
    </section>
  );
}
