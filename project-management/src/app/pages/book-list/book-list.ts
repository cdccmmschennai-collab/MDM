import { Component } from '@angular/core';
import { Book, BookService } from '../../services/books.service';
import { FormsModule } from '@angular/forms';
import { TableModule } from 'primeng/table';
import { DialogModule } from 'primeng/dialog';
import { ButtonModule } from 'primeng/button';
import { ToolbarModule } from 'primeng/toolbar';
import { InputTextModule } from 'primeng/inputtext';
import { CommonModule } from '@angular/common';

@Component({
  selector: 'app-book-list',
  imports: [CommonModule,FormsModule,TableModule,
    DialogModule,
    ButtonModule,
    ToolbarModule,
    InputTextModule],
  templateUrl: './book-list.html',
  styleUrl: './book-list.scss',
})
export class BookList {

  books: Book[] = [];
  bookDialog: boolean = false;
  book: Book = { title: '', author: '', published_date: '' };
  isEdit: boolean = false;

  constructor(private bookService: BookService) {}

  ngOnInit() {
    this.loadBooks();
  }

  loadBooks() {
    this.bookService.getBooks().subscribe(data => this.books = data);
  }

  openNew() {
    this.book = { title: '', author: '', published_date: '' };
    this.isEdit = false;
    this.bookDialog = true;
  }

  editBook(book: Book) {
    this.book = { ...book };
    this.isEdit = true;
    this.bookDialog = true;
  }

  deleteBook(book: Book) {
    if (confirm('Are you sure you want to delete this book?')) {
      this.bookService.deleteBook(book.id!).subscribe(() => this.loadBooks());
    }
  }

  saveBook() {
    if (this.isEdit) {
      this.bookService.updateBook(this.book).subscribe(() => {
        this.loadBooks();
        this.bookDialog = false;
      });
    } else {
      this.bookService.createBook(this.book).subscribe(() => {
        this.loadBooks();
        this.bookDialog = false;
      });
    }
  }

  hideDialog() {
    this.bookDialog = false;
  }


}
