const BASE_URL = "/api";

export interface Book {
  id: number;
  title: string;
  author: string;
  price_cents: number;
}

export interface CartLine {
  book: Book;
  quantity: number;
}

/** Load the books that match a search. */
export async function fetchBooks(search: string): Promise<Book[]> {
  const response = await fetch(`${BASE_URL}/books?search=${encodeURIComponent(search)}`);
  return response.json();
}

/** Sign in and return the token for later requests. */
export async function signIn(email: string, password: string): Promise<string> {
  const response = await fetch(`${BASE_URL}/accounts/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  if (!response.ok) {
    throw new Error("Wrong email or password");
  }
  const data = await response.json();
  return data.token;
}

/** Send the cart to the server and create an order. */
export async function submitOrder(lines: CartLine[], cardToken: string, token: string) {
  const response = await fetch(`${BASE_URL}/orders`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
    body: JSON.stringify({
      lines: lines.map((line) => ({ book_id: line.book.id, quantity: line.quantity })),
      card_token: cardToken,
    }),
  });
  if (!response.ok) {
    throw new Error("The order could not be placed");
  }
  return response.json();
}
