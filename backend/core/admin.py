from django.contrib import admin
from .models import (ApiCase, ApiToken, AssertionMethod, AssertionTemplate, CaseTemplate,
                     CaseIdCounter, Environment, GlobalVariable, Keyword, MockRule,
                     NotifyConfig, OperationLog, PlatformConfig, Project,
                     ProjectMember, Run, RunResult, Schedule, Suite, UiCase,
                     UiStep, UserProfile)

for model in (Project, ApiCase, UiCase, UiStep, Environment, Run, RunResult,
              Keyword, AssertionMethod, AssertionTemplate, CaseTemplate, CaseIdCounter,
              NotifyConfig, Suite, Schedule, GlobalVariable, MockRule,
              OperationLog, PlatformConfig, UserProfile, ProjectMember, ApiToken):
    admin.site.register(model)
