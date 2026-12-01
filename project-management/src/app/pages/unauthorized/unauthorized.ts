import { Component } from '@angular/core';
import { ActivatedRoute } from '@angular/router';
import { SharedModule } from '../../shared/shared-module';

@Component({
  selector: 'app-unauthorized',
  imports: [SharedModule],
  templateUrl: './unauthorized.html',
  styleUrl: './unauthorized.scss',
})
export class Unauthorized {
  message = '';
  constructor(private route: ActivatedRoute) { }

  ngOnInit() {
    this.message = this.route.snapshot.queryParamMap.get('message') || '';
  }

}
