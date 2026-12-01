import { Component } from '@angular/core';
import {  Student, StudentService } from '../../services/student.service';
import { Router } from '@angular/router';
import { SharedModule } from '../../shared/shared-module';

@Component({
  selector: 'app-student',
  imports: [SharedModule],
  templateUrl: './student.html',
  styleUrl: './student.scss',
})
export class StudentComponent {

  students: Student[] = [];
  selectedStudent: Student | null = null;
  studentDialog: boolean = false;
  submitted: boolean = false;
  newStudent: boolean = false;
  permissions: any;

  constructor(private studentService: StudentService,private router: Router) {}

  ngOnInit(): void {
    this.loadStudents();
    this.openNew(null);
    this.permissions = history.state.permissions || {};

    console.log('Permissions:', this.permissions);
  }

  loadStudents() {
    this.studentService.getStudents().subscribe(data => {
  this.students = data;
  console.log('Fetched students:', data);  // your additional log
});
  }

  openNew(fromWhere:any) {
    this.selectedStudent = {
      id: 0,
      name: '',
      email: '',
      address: { street: '', city: '', zip_code: '' }
    };
    if(fromWhere){
      this.submitted = false;
      this.newStudent = true;
      this.studentDialog = true;
    }
  
  }

  editStudent(student: Student) {
    this.selectedStudent = { ...student };
    this.studentDialog = true;
    this.newStudent = false;
  }

  deleteStudent(student: Student) {
    if (confirm(`Delete ${student.name}?`)) {
      this.studentService.deleteStudent(student.id).subscribe(() => this.loadStudents());
    }
  }

  saveStudent() {
    this.submitted = true;
    if (this.selectedStudent) {
      if (this.newStudent) {
        this.studentService.addStudent(this.selectedStudent).subscribe(() => this.loadStudents());
      } else {
        this.studentService.updateStudent(this.selectedStudent).subscribe(() => this.loadStudents());
      }
      this.studentDialog = false;
      this.selectedStudent = null;
    }
  }

  hideDialog() {
    this.studentDialog = false;
    this.selectedStudent = null;
  }
}
