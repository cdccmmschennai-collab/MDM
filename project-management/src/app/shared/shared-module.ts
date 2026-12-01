import { NgModule } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { TableModule } from 'primeng/table';
import { DialogModule } from 'primeng/dialog';
import { ButtonModule } from 'primeng/button';
import { ToolbarModule } from 'primeng/toolbar';
import { InputTextModule } from 'primeng/inputtext';
import { CardModule } from 'primeng/card';
import { CharacterCountDirective } from '../directive/character-count-directive';
import { CanDirective } from '../directive/can.directive';
import { PageLayout } from './page-layout/page-layout';
import { ConfirmationService, MessageService } from 'primeng/api';
import { FileUploadModule } from 'primeng/fileupload';
import { MessageModule } from 'primeng/message';
import { ConfirmDialogModule } from 'primeng/confirmdialog';
import { ToastModule } from 'primeng/toast';
import { SelectModule } from 'primeng/select';
import { RadioButtonModule } from 'primeng/radiobutton';
import { TextareaModule } from 'primeng/textarea';
import { CheckboxModule } from 'primeng/checkbox';
import { TagModule } from 'primeng/tag';
import { ChipModule } from 'primeng/chip';
import { AccordionModule } from 'primeng/accordion';
import { BadgeModule } from 'primeng/badge';
import { OverlayBadgeModule } from 'primeng/overlaybadge';
import { AutoCompleteModule } from 'primeng/autocomplete';
import { MultiSelectModule } from 'primeng/multiselect';

@NgModule({
  declarations: [],
  imports: [
    CommonModule,CharacterCountDirective,CanDirective,PageLayout,FileUploadModule,
    MessageModule,ConfirmDialogModule ,ToastModule,SelectModule,RadioButtonModule,TextareaModule,AccordionModule,
    BadgeModule,OverlayBadgeModule,AutoCompleteModule,MultiSelectModule
  ],
   exports: [
    CommonModule,
    FormsModule,
    TableModule,
    DialogModule,
    ButtonModule,
    ToolbarModule,
    InputTextModule,
    CardModule,CharacterCountDirective,CanDirective,PageLayout,
    FileUploadModule,MessageModule,ConfirmDialogModule,ToastModule,SelectModule,RadioButtonModule,CheckboxModule,
    TagModule,ChipModule,AccordionModule,BadgeModule,OverlayBadgeModule,AutoCompleteModule,MultiSelectModule
  ],
  providers:[MessageService,ConfirmationService]
})
export class SharedModule { }
