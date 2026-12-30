import { Component } from '@angular/core';
import { RouterLink } from '@angular/router';
import { SharedModule } from '../../shared/shared-module';
import { DailyProductionPage } from '../daily-production/daily-production';

/** Project 1101 > Daily Production: as in Project 1100 (daily target, material codes of the day), and below it the
 *  Material Codes generated on every day. */
@Component({
  selector: 'app-project-daily-production',
  imports: [SharedModule, RouterLink],
  templateUrl: './project-daily-production.html',
  styleUrls: ['../../shared/_project-list-page.scss', '../daily-production/daily-production.scss'],
})
export class ProjectDailyProduction extends DailyProductionPage {}
