import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';
import { environment } from '../../environments/environment';

export interface Book {
  id?: number;
  title: string;
  author: string;
  published_date: string;
}

@Injectable({
  providedIn: 'root'
})
export class BookService {

  private apiUrl =  environment.apiUrl +'books/'; 

  constructor(private http: HttpClient) {}

  /** GET all books */
  getBooks(): Observable<Book[]> {
    return this.http.get<Book[]>(this.apiUrl);
  }

  /** POST create a new book */
  createBook(book: Book): Observable<Book> {
    return this.http.post<Book>(this.apiUrl, book);
  }

  /** PUT update an existing book */
  updateBook(book: Book): Observable<Book> {
    return this.http.put<Book>(`${this.apiUrl}${book.id}/`, book);
  }

  /** DELETE a book by ID */
  deleteBook(id: number): Observable<any> {
    return this.http.delete(`${this.apiUrl}${id}/`);
  }
}
