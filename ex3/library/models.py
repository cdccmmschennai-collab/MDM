import re

from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.core.validators import RegexValidator
import uuid

from django.forms import ValidationError

# Create your models here.

# Create your models here.
# class Book(models.Model):
#     title = models.CharField(max_length=200)
#     author = models.CharField(max_length=100)
#     published_date = models.DateField()

#     def __str__(self):
#         return self.title

# class Student(models.Model):
#     name = models.CharField(max_length=100)
#     email = models.EmailField()

# class StudentAddress(models.Model):
#     student = models.OneToOneField(Student, on_delete=models.CASCADE, related_name='address')
#     street = models.CharField(max_length=255)
#     city = models.CharField(max_length=100)
#     zip_code = models.CharField(max_length=20)

def normalize(value):
    if not value:
        return ""
    return re.sub(r'[\s_/-]', '', value).lower()

class TimeStampedUserModel(models.Model):
    id = models.AutoField(primary_key=True)
    created_date = models.DateTimeField(auto_now_add=True)
    modified_date = models.DateTimeField(auto_now=True)
    created_by = models.IntegerField(blank=True, null=True)
    modified_by = models.IntegerField(blank=True, null=True)

    class Meta:
        abstract = True  


class UomMaster(TimeStampedUserModel):    
    uom_code = models.CharField(max_length=3, unique=True)
    uom_description = models.CharField(max_length=15, unique=True)
    
    class Meta:
        db_table = 'mdm_uom_master'
        verbose_name = 'Unit of Measure'
        verbose_name_plural = 'Units of Measure'

    def __str__(self):
        return f"{self.uom_code} - {self.uom_description}"
    

    
class AttributeMaster(TimeStampedUserModel):    
    attribute_value = models.CharField(max_length=40, unique=True)   
    normalized_attribute_value = models.CharField(max_length=40,db_index=True,null=True,blank=True) 
    
    class Meta:
        db_table = 'mdm_attribute_master'
        verbose_name = 'attribute definitions and values'
        verbose_name_plural = 'attribute definitions and values'

    def __str__(self):
        return f"{self.attribute_value}"
  
    def save(self, *args, **kwargs):
       self.normalized_attribute_value = normalize(self.attribute_value)
       super().save(*args, **kwargs)


class AttributeValuesUnits(TimeStampedUserModel):
    attribute_units = models.CharField(max_length=8, unique=True)
    attribute_description = models.CharField(max_length=15, unique=True)

    class Meta:
        db_table = 'mdm_attribute_values_units'

    def __str__(self):
        return self.attribute_units


class ManufacturerDetails(TimeStampedUserModel):
    manufacturer_code = models.CharField(
        max_length=10,
        unique=True,
        validators=[
            RegexValidator(
                regex=r'^\d{1,10}$',
                message="Manufacturer code must contain up to 10 digits."
            )
        ]
    )
    manufacturer_name = models.CharField(max_length=200, unique=True)
    # Optional, used by part number verification (library/services/mpn_verifier.py):
    # website = the manufacturer's own domain (pages there count as official sources);
    # product_search_url = the site's search page with {mpn} where the part number goes,
    # opened first to find the product page / catalogue.
    website = models.CharField(max_length=200, blank=True, default='')
    product_search_url = models.CharField(max_length=500, blank=True, default='')
    
    class Meta:
        db_table = 'mdm_manufacturer_details'

    def __str__(self):
        return self.manufacturer_name
    

class ManufacturerProfile(TimeStampedUserModel):
    manufacturer_profile_ref = models.CharField(max_length=20,unique=True)

    class Meta:
        db_table = 'mdm_manufacturer_profile'

    def __str__(self):
        return self.manufacturer_profile_ref
    

class DisciplineMaster(TimeStampedUserModel):
    discipline = models.CharField(max_length=20, unique=True)
    # 2 digits, used in the Material Codes of Project 1101; given once by library/services/project_codes.py
    discipline_code = models.CharField(max_length=2, unique=True, null=True, blank=True, editable=False)

    class Meta:
        db_table = "mdm_discipline_master"
        verbose_name = "Discipline Master"
        verbose_name_plural = "Discipline Masters"

    def __str__(self):
        return self.discipline
    
class ItemCategoryMaster(TimeStampedUserModel):
    item_category = models.CharField(max_length=20, unique=True)    

    class Meta:
        db_table = "mdm_item_category_master"
        verbose_name = "Item Category Master"
        verbose_name_plural = "Item Category Masters"

    def __str__(self):
        return self.item_category
    
class ValueMaster(TimeStampedUserModel):
    item_value_description = models.CharField(max_length=30, db_index=True)  # indexed: list is ordered by it (~400k rows)
    item_value_abbreviation = models.CharField(max_length=30)    
    normalized_description = models.CharField( max_length=30, null=True,blank=True,db_index=True)
    normalized_abbreviation  = models.CharField( max_length=30, null=True,blank=True,db_index=True)

    class Meta:
        db_table = "mdm_value_master"
        verbose_name = "Item Master"
        verbose_name_plural = "Item value Masters"

    def __str__(self):
        return self.item_value_description
    
    def save(self, *args, **kwargs):
        self.normalized_description = normalize(
            self.item_value_description
        )
        self.normalized_abbreviation = normalize(
            self.item_value_abbreviation
        )
        super().save(*args, **kwargs)
    

class ManufacturerReferenceDetails(TimeStampedUserModel):
    hers_number = models.CharField(max_length=18,blank=True,null=True)
    material_number = models.ForeignKey('ItemSource',to_field='material_code', db_column='material_number',on_delete=models.PROTECT,related_name='material_number_reference_details')     
    manufacturer = models.ForeignKey(ManufacturerDetails,on_delete=models.PROTECT,related_name="reference_details", related_query_name="reference_detail")
    manufacturer_part_number = models.CharField(max_length=40)
    oem_part_number = models.CharField(max_length=100,blank=True,null=True)
    oem_model_number = models.CharField(max_length=100,blank=True,null=True)
    oem_serial_number = models.CharField(max_length=64,blank=True,null=True)
    drawing_number = models.CharField(max_length=64,blank=True,null=True)
    position_number = models.CharField( max_length=35, blank=True, null=True)
    tag_number = models.CharField( max_length=40, blank=True,  null=True  )
    assembly_number = models.CharField( max_length=15, blank=True, null=True )
    material_status = models.CharField( max_length=2, blank=True, null=True )    

    class Meta:
        db_table = "mdm_manufacturer_reference_details"
        constraints = [
            
            # models.UniqueConstraint(
            #     fields=["manufacturer", "manufacturer_part_number"],
            #     name="uq_mfr_part_per_manufacturer"
            # ),
            
            # models.UniqueConstraint(
            #     fields=["hers_number", "material_number"],
            #     name="uq_hers_material"
            # ),
            
            # models.UniqueConstraint(
            #     fields=["oem_part_number"],
            #     condition=models.Q(oem_part_number__isnull=False),
            #     name="uq_oem_part_number"
            # ),
        ]

    def __str__(self):
        return f"{self.manufacturer_part_number} ({self.manufacturer})"
    

    
class MDMConfig(models.Model):
    mdm_group = models.CharField(max_length=30)
    mdm_key = models.TextField()
    mdm_value = models.TextField()

    class Meta:
        db_table = 'mdm_config'            

    def __str__(self):
        return f"{self.mdm_group} - {self.mdm_key}"
        
        
        
class ProjectConfiguration(TimeStampedUserModel):
    project_code = models.CharField(max_length=8,unique=True)
    client_name = models.CharField(max_length=100)        
    no_of_user = models.CharField(max_length=3)
    coding_logic = models.CharField(max_length=20)
    type_of_logic = models.CharField(max_length=20,blank=True,null=True)
    short_desc_delimiter = models.CharField(max_length=20,blank=True,null=True)
    nm_code_length = models.IntegerField()
    seq_code_prefix = models.IntegerField()
    remarks = models.TextField( null=True, blank=True)
    
    class Meta:
        db_table = 'mdm_project_configuration'

    def __str__(self):
        return f"{self.project_code} - {self.client_name}"
    
class NounMaster(TimeStampedUserModel):
    noun_name = models.CharField(max_length=20, unique=True)

    class Meta:
        db_table = "mdm_noun_master"        

    def __str__(self):
        return self.noun_name
    
class ModifierMaster(TimeStampedUserModel):
    modifier_name = models.CharField(max_length=20, unique=True)

    class Meta:
        db_table = "mdm_modifier_master"        

    def __str__(self):
        return self.modifier_name

# models.py
class UploadJob(models.Model):
    job_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    status = models.CharField(
        max_length=20,
        choices=[('pending', 'Pending'), ('processing', 'Processing'),
                 ('completed', 'Completed'), ('failed', 'Failed')],
        default='pending'
    )
    model_type = models.CharField(max_length=50)
    file = models.CharField(max_length=500)
    total_rows = models.IntegerField(default=0)
    processed_rows = models.IntegerField(default=0)
    success_count = models.IntegerField(default=0)
    failed_count = models.IntegerField(default=0)
    report_file = models.CharField(max_length=500, null=True, blank=True)
    error = models.TextField(null=True, blank=True)
    created_by = models.CharField(max_length=100)
    created_date = models.DateTimeField(auto_now_add=True)

#TemplateMaster model
class TemplateMaster(TimeStampedUserModel):
    template_id = models.BigIntegerField(unique=True,editable=False)
    noun = models.ForeignKey('NounMaster',on_delete=models.CASCADE,related_name='templates')
    modifier1 = models.ForeignKey('ModifierMaster',null=True,blank=True,on_delete=models.CASCADE,related_name='modifier1_templates')
    modifier2 = models.ForeignKey('ModifierMaster',null=True,blank=True,on_delete=models.CASCADE,related_name='modifier2_templates')
    modifier3 = models.ForeignKey('ModifierMaster',null=True,blank=True,on_delete=models.CASCADE,related_name='modifier3_templates')


    class Meta:
        db_table = 'mdm_template_master'

        # Prevent duplicate templates
        constraints = [
            models.UniqueConstraint(
                fields=['noun', 'modifier1', 'modifier2', 'modifier3'],
                name='uq_template_combination'
            ),

            # Enforce modifier order (no gaps)
            models.CheckConstraint(
                name='chk_modifier_sequence',
                check=(
                    (
                        models.Q(modifier1__isnull=False) |
                        (
                            models.Q(modifier2__isnull=True) &
                            models.Q(modifier3__isnull=True)
                        )
                    ) &
                    (
                        models.Q(modifier2__isnull=False) |
                        models.Q(modifier3__isnull=True)
                    )
                )
            ),

            # Prevent duplicate modifier usage
            models.CheckConstraint(
                name='chk_unique_modifiers',
                check=(
                    (
                        models.Q(modifier1__isnull=True) |
                        models.Q(modifier2__isnull=True) |
                        ~models.Q(modifier1=models.F('modifier2'))
                    ) &
                    (
                        models.Q(modifier1__isnull=True) |
                        models.Q(modifier3__isnull=True) |
                        ~models.Q(modifier1=models.F('modifier3'))
                    ) &
                    (
                        models.Q(modifier2__isnull=True) |
                        models.Q(modifier3__isnull=True) |
                        ~models.Q(modifier2=models.F('modifier3'))
                    )
                )
            )
        ]

    def clean(self):
        
        if(self.modifier1 is None):
            raise ValidationError("Modifier1 must be selected")

        if self.modifier2 and not self.modifier1:
            raise ValidationError("Modifier2 cannot be selected without Modifier1")

        if self.modifier3 and not self.modifier2:
            raise ValidationError("Modifier3 cannot be selected without Modifier2")
        
        duplicate_qs = TemplateMaster.objects.filter(
            noun=self.noun,
            modifier1=self.modifier1,
            modifier2=self.modifier2,
            modifier3=self.modifier3,
        )
        if self.pk:
            duplicate_qs = duplicate_qs.exclude(pk=self.pk)

        if duplicate_qs.exists():
            raise ValidationError("A template with the same noun and modifiers already exists.")


        # Prevent duplicates
        mods = [self.modifier1, self.modifier2, self.modifier3]
        mods = [m for m in mods if m is not None]
        if len(mods) != len(set(mods)):
            raise ValidationError("Same modifier cannot be used more than once")

    def save(self, *args, **kwargs):
        self.full_clean()  # ensure clean() is called
        if not self.pk and not self.template_id:  # only for new instance
            self.template_id = self.generate_template_id()
        super().save(*args, **kwargs)

    @staticmethod    
    def generate_template_id():
        from django.db import transaction

        with transaction.atomic(): 
            # Step 1: Try to get the max template_id
            last_template = TemplateMaster.objects.select_for_update().order_by('-template_id').first()
            if last_template:
                return last_template.template_id + 1

            # No template exists → fetch starting number
            config = ProjectConfiguration.objects.first()  # adjust filter for nmcode_id if needed
            if not config or not config.nm_code_length:
                raise ValueError("No configuration found to generate template_id")
            if not config.nm_code_length:   
                raise ValueError("No MDM configuration found for NM Code length")
            #  get mdm_value  from mdmconfig mdm_group=NM Code && mdm_key=config.nm_code_length and mdm_value is starting number
            mdm_config = MDMConfig.objects.filter(mdm_group='NM Code', mdm_key=config.nm_code_length).first()
            if not mdm_config:
                raise ValueError("No MDM configuration found for NM Code length")

            return int(mdm_config.mdm_value)

    def __str__(self):
        return f"{self.noun} - {self.modifier1 or '--'} - {self.modifier2 or '--'} - {self.modifier3 or '--'}"
    

class TemplateAttribute(TimeStampedUserModel):
    template = models.ForeignKey('TemplateMaster', on_delete=models.CASCADE, related_name='attributes')
    attribute = models.ForeignKey('AttributeMaster',on_delete=models.CASCADE, related_name='template_attributes')
    sequence_number = models.IntegerField()
    mandatory = models.BooleanField(default=False)
    shortdescind = models.BooleanField(default=False)
    header = models.BooleanField(default=False)
    classid = models.CharField(max_length=100, null=True, blank=True)
    abbreviation = models.CharField(max_length=100, null=True, blank=True)

    class Meta:
        db_table = 'mdm_template_attributes'

        constraints = [
            models.UniqueConstraint(
                fields=['template', 'attribute'],
                name='uq_template_attribute'
            )
        ]

    def __str__(self):
        return f"{self.template} → {self.attribute}"
    



#classification model
class ClassificationValue(TimeStampedUserModel):
    template = models.ForeignKey('ClassificationMaster', to_field='template_id',db_column='template_id',on_delete=models.PROTECT,related_name='template_id_classification')     
    noun = models.ForeignKey('NounMaster',on_delete=models.CASCADE,related_name='classification_nonu')
    modifier1 = models.ForeignKey('ModifierMaster',null=True,blank=True,on_delete=models.CASCADE,related_name='modifier1_classification')
    modifier2 = models.ForeignKey('ModifierMaster',null=True,blank=True,on_delete=models.CASCADE,related_name='modifier2_classification')
    modifier3 = models.ForeignKey('ModifierMaster',null=True,blank=True,on_delete=models.CASCADE,related_name='modifier3_classification')
    item_code = models.ForeignKey('ItemSource',to_field='material_code', db_column='item_code',on_delete=models.PROTECT,related_name='material_code_classification')     
    isCompleted = models.BooleanField(default=False)

    class Meta:
        db_table = 'mdm_classification_value'

        # Prevent duplicate templates
        constraints = [
            models.UniqueConstraint(
                fields=['noun', 'modifier1', 'modifier2', 'modifier3','item_code','template_id'],
                name='uq_cv_template_combination'
            ),

            # Enforce modifier order (no gaps)
            models.CheckConstraint(
                name='chk_cv_modifier_sequence',
                check=(
                    (
                        models.Q(modifier1__isnull=False) |
                        (
                            models.Q(modifier2__isnull=True) &
                            models.Q(modifier3__isnull=True)
                        )
                    ) &
                    (
                        models.Q(modifier2__isnull=False) |
                        models.Q(modifier3__isnull=True)
                    )
                )
            ),

            # Prevent duplicate modifier usage
            models.CheckConstraint(
                name='chk_cv_unique_modifiers',
                check=(
                    (
                        models.Q(modifier1__isnull=True) |
                        models.Q(modifier2__isnull=True) |
                        ~models.Q(modifier1=models.F('modifier2'))
                    ) &
                    (
                        models.Q(modifier1__isnull=True) |
                        models.Q(modifier3__isnull=True) |
                        ~models.Q(modifier1=models.F('modifier3'))
                    ) &
                    (
                        models.Q(modifier2__isnull=True) |
                        models.Q(modifier3__isnull=True) |
                        ~models.Q(modifier2=models.F('modifier3'))
                    )
                )
            )
        ]

    def clean(self):
               

        if self.modifier2 and not self.modifier1:
            raise ValidationError("Modifier2 cannot be selected without Modifier1")

        if self.modifier3 and not self.modifier2:
            raise ValidationError("Modifier3 cannot be selected without Modifier2")
        
        duplicate_qs = ClassificationValue.objects.filter(
            noun=self.noun,
            modifier1=self.modifier1,
            modifier2=self.modifier2,
            modifier3=self.modifier3,
            item_code=self.item_code,
            template_id=self.template_id,
        )
        if self.pk:
            duplicate_qs = duplicate_qs.exclude(pk=self.pk)

        if duplicate_qs.exists():
            raise ValidationError("A template with the same noun and modifiers already exists.")


        # Prevent duplicates
        mods = [self.modifier1, self.modifier2, self.modifier3]
        mods = [m for m in mods if m is not None]
        if len(mods) != len(set(mods)):
            raise ValidationError("Same modifier cannot be used more than once")

    def save(self, *args, **kwargs):
        self.full_clean()  # ensure clean() is called        
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.noun} - {self.modifier1 or '--'} - {self.modifier2 or '--'} - {self.modifier3 or '--'}"
    

class ClassificationValueAttribute(TimeStampedUserModel):
    template = models.ForeignKey('ClassificationValue', on_delete=models.CASCADE, related_name='attributes')
    attribute = models.ForeignKey('AttributeMaster',on_delete=models.CASCADE, related_name='classification_attributes')
    value= models.ForeignKey('ValueMaster',null=True,blank=True,on_delete=models.CASCADE, related_name='classification_attributes_values')
    sequence_number = models.IntegerField()
    mandatory = models.BooleanField(default=False)
    shortdescind = models.BooleanField(default=False)
    header = models.BooleanField(default=False)
    classid = models.CharField(max_length=100, null=True, blank=True)
    abbreviation = models.CharField(max_length=100, null=True, blank=True)

    class Meta:
        db_table = 'mdm_classification_value_attributes'
        ordering = ['sequence_number'] 

        constraints = [
            models.UniqueConstraint(
                fields=['template', 'attribute','value'],
                name='uq_template_attribute_value'
            )
        ]

    def __str__(self):
        return f"{self.template} → {self.attribute}"
    

#classification master model
class ClassificationMaster(TimeStampedUserModel):
    template_id = models.BigIntegerField(unique=True)
    noun = models.ForeignKey('NounMaster',on_delete=models.CASCADE,related_name='classification_master_nonu')
    modifier1 = models.ForeignKey('ModifierMaster',null=True,blank= True,on_delete=models.CASCADE,related_name='modifier1_classification_master')
    modifier2 = models.ForeignKey('ModifierMaster',null=True,blank=True,on_delete=models.CASCADE,related_name='modifier2_classification_master')
    modifier3 = models.ForeignKey('ModifierMaster',null=True,blank=True,on_delete=models.CASCADE,related_name='modifier3_classification_master')


    class Meta:
        db_table = 'mdm_classification_master'

        # Prevent duplicate templates
        constraints = [
            models.UniqueConstraint(
                fields=['noun', 'modifier1', 'modifier2', 'modifier3'],
                name='uq_cm_template_combination'
            ),
            models.CheckConstraint(
                name='chk_cm_modifier_sequence',
                check=(
                        # If modifier2 is set, modifier1 must be set
                        (
                            models.Q(modifier2__isnull=True) |
                            models.Q(modifier1__isnull=False)
                        ) &
                        # If modifier3 is set, modifier2 must be set
                        (
                            models.Q(modifier3__isnull=True) |
                            models.Q(modifier2__isnull=False)
                        )
                    )
                ),
           
            # Prevent duplicate modifier usage
            models.CheckConstraint(
                name='chk_cm_unique_modifiers',
                check=(
                    (
                        models.Q(modifier1__isnull=True) |
                        models.Q(modifier2__isnull=True) |
                        ~models.Q(modifier1=models.F('modifier2'))
                    ) &
                    (
                        models.Q(modifier1__isnull=True) |
                        models.Q(modifier3__isnull=True) |
                        ~models.Q(modifier1=models.F('modifier3'))
                    ) &
                    (
                        models.Q(modifier2__isnull=True) |
                        models.Q(modifier3__isnull=True) |
                        ~models.Q(modifier2=models.F('modifier3'))
                    )
                )
            )
        ]

    def clean(self):

        if self.modifier2 and not self.modifier1:
            raise ValidationError("Please select Modifier1 before selecting Modifier2")

        if self.modifier3 and not self.modifier2:
            raise ValidationError("Please select Modifier2 before selecting Modifier3")
        
        duplicate_qs = ClassificationMaster.objects.filter(
            noun=self.noun,
            modifier1=self.modifier1,
            modifier2=self.modifier2,
            modifier3=self.modifier3,
        )
        if self.pk:
            duplicate_qs = duplicate_qs.exclude(pk=self.pk)

        if duplicate_qs.exists():
            raise ValidationError("A template with the same noun and modifiers already exists.")


        # Prevent duplicates
        mods = [self.modifier1, self.modifier2, self.modifier3]
        mods = [m for m in mods if m is not None]
        if len(mods) != len(set(mods)):
            raise ValidationError("Same modifier cannot be used more than once")

    def save(self, *args, **kwargs):
        self.full_clean()  # ensure clean() is called        
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.noun} - {self.modifier1 or '--'} - {self.modifier2 or '--'} - {self.modifier3 or '--'}"
    

class ClassificationMasterAttribute(TimeStampedUserModel):
    template = models.ForeignKey('ClassificationMaster', on_delete=models.CASCADE, related_name='attributes')
    attribute = models.ForeignKey('AttributeMaster',on_delete=models.CASCADE, related_name='cm_attributes')    
    sequence_number = models.IntegerField()
    mandatory = models.BooleanField(default=False,)
    shortdescind = models.BooleanField(default=False)
    header = models.BooleanField(default=False)
    classid = models.CharField(max_length=100, null=True, blank=True)
    abbreviation = models.CharField(max_length=100, null=True, blank=True)

    class Meta:
        db_table = 'mdm_classification_master_attributes'
        ordering = ['sequence_number'] 

        constraints = [
            models.UniqueConstraint(
                fields=['template', 'attribute'],
                name='uq_cm_template_attribute'
            )
        ]

    def __str__(self):
        return f"{self.template} → {self.attribute}"
    
class MaterialGroup(TimeStampedUserModel):
    material_group_id = models.CharField(max_length=10,unique=True)
    material_desc = models.CharField(max_length=200)

    class Meta:
        db_table = "mdm_material_group"

    def __str__(self):
        return f"{self.material_group_id} - {self.material_desc}"
    

    
class ItemSource(TimeStampedUserModel):
    material_code = models.CharField(max_length=18,unique=True,verbose_name="Material Code", validators=[
            RegexValidator(
                regex=r'^\d{1,18}$',
                message="Material Code must contain up to 18 digits."
            )])
    short_desc = models.CharField(max_length=40,verbose_name="Short Description")
    uom = models.ForeignKey('UomMaster',on_delete=models.PROTECT,verbose_name="Unit of Measure")
    discipline = models.ForeignKey('DisciplineMaster',on_delete=models.PROTECT,verbose_name="Discipline")
    material_group = models.ForeignKey('MaterialGroup',on_delete=models.PROTECT,verbose_name="Material Group")
    classification_template = models.ForeignKey('ClassificationMaster',to_field='template_id',on_delete=models.PROTECT,related_name='item_sources_classification', null=True, blank=True) 
    enriched_template = models.ForeignKey('ClassificationMaster',to_field='template_id',on_delete=models.PROTECT,related_name='enrished_classification', null=True, blank=True)    
    company_code = models.CharField(max_length=5,verbose_name="Company Code")
    basic_text = models.TextField(max_length=4000,blank=True, null=True, verbose_name="Basic Text")
    internal_comments = models.TextField(max_length=4000,blank=True,null=True, verbose_name="Internal Comments")
    inspection_text = models.TextField(max_length=4000,blank=True,null=True, verbose_name="Inspection Text")
    po_text = models.TextField(max_length=4000,blank=True,null=True, verbose_name="PO Text")

    class Meta:
        db_table = "mdm_item_source"        

    def __str__(self):
        return f"{self.material_code} - {self.short_desc}"
    

#ItemMaster model
class ItemMaster(TimeStampedUserModel):
    # null for items enriched straight from ItemSource (no ClassificationValue record exists)
    classification=models.ForeignKey('ClassificationValue',on_delete=models.PROTECT,related_name='classification_item_master',null=True,blank=True)
    # completion flag for items without a ClassificationValue (those use classification.isCompleted)
    isCompleted = models.BooleanField(default=False)
    template = models.ForeignKey('ClassificationMaster', to_field='template_id',db_column='template_id',on_delete=models.PROTECT,related_name='template_id_item_master')     
    noun = models.ForeignKey('NounMaster',on_delete=models.CASCADE,related_name='_item_master_nonu')
    modifier1 = models.ForeignKey('ModifierMaster',null=True,blank=True,on_delete=models.CASCADE,related_name='item_masters_as_modifier1')
    modifier2 = models.ForeignKey('ModifierMaster',null=True,blank=True,on_delete=models.CASCADE,related_name='item_masters_as_modifier2')
    modifier3 = models.ForeignKey('ModifierMaster',null=True,blank=True,on_delete=models.CASCADE,related_name='item_masters_as_modifier3')
    item_code = models.ForeignKey('ItemSource',to_field='material_code', db_column='item_code',on_delete=models.PROTECT,related_name='material_code_item_master')
    short_desc=short_desc = models.CharField(max_length=40,verbose_name="Short Description")
    uom = models.ForeignKey('UomMaster',on_delete=models.PROTECT,verbose_name="Unit of Measure")
    discipline = models.ForeignKey('DisciplineMaster',on_delete=models.PROTECT,verbose_name="Discipline")
    material_group = models.ForeignKey('MaterialGroup',on_delete=models.PROTECT,verbose_name="Material Group")
    company_code = models.CharField(max_length=5,verbose_name="Company Code")
    basic_text = models.TextField(max_length=4000,blank=True,verbose_name="Basic Text")
    internal_comments = models.TextField(max_length=4000,blank=True,verbose_name="Internal Comments")
    inspection_text = models.TextField(max_length=4000,blank=True,verbose_name="Inspection Text")
    po_text = models.TextField(max_length=4000,blank=True,verbose_name="PO Text")

    class Meta:
        db_table = 'mdm_item_master'
       
    def clean(self):
      

        if self.modifier2 and not self.modifier1:
            raise ValidationError("Modifier2 cannot be selected without Modifier1")

        if self.modifier3 and not self.modifier2:
            raise ValidationError("Modifier3 cannot be selected without Modifier2")
        
        # Prevent duplicate ItemMaster records with same noun/modifiers/item_code/template
        duplicate_qs = ItemMaster.objects.filter(
            noun=self.noun,
            modifier1=self.modifier1,
            modifier2=self.modifier2,
            modifier3=self.modifier3,
            item_code=self.item_code,
            template_id=self.template_id,
        )
        if self.pk:
            duplicate_qs = duplicate_qs.exclude(pk=self.pk)

        if duplicate_qs.exists():
            raise ValidationError("An ItemMaster with the same noun, modifiers and item code already exists.")


        # Prevent duplicates
        mods = [self.modifier1, self.modifier2, self.modifier3]
        mods = [m for m in mods if m is not None]
        if len(mods) != len(set(mods)):
            raise ValidationError("Same modifier cannot be used more than once")

    def save(self, *args, **kwargs):
        self.full_clean()  # ensure clean() is called        
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.noun} - {self.modifier1 or '--'} - {self.modifier2 or '--'} - {self.modifier3 or '--'}"
    

class ItemMasterManufacturerReference(TimeStampedUserModel):
    ItemMaster=models.ForeignKey('ItemMaster',on_delete=models.CASCADE,related_name='ItemMaster_references') 
    hers_number = models.CharField(max_length=18,blank=True,null=True)
    material_number = models.ForeignKey('ItemSource',to_field='material_code', db_column='material_number',on_delete=models.PROTECT,related_name='material_number_enrished_reference_details')     
    manufacturer = models.ForeignKey(ManufacturerDetails,on_delete=models.PROTECT,related_name="item_master_references", related_query_name="item_master_references")
    manufacturer_part_number = models.CharField(max_length=40)
    oem_part_number = models.CharField(max_length=100,blank=True,null=True)
    oem_model_number = models.CharField(max_length=100,blank=True,null=True)    
    oem_serial_number = models.CharField(max_length=64,blank=True,null=True)
    drawing_number = models.CharField(max_length=64,blank=True,null=True)
    position_number = models.CharField( max_length=35, blank=True, null=True)
    tag_number = models.CharField( max_length=40, blank=True,  null=True  )
    assembly_number = models.CharField( max_length=15, blank=True, null=True )
    material_status = models.CharField( max_length=2, blank=True, null=True )

    class Meta:
        db_table = "mdm_item_master_manufacturer_reference"
        constraints = [           
        ]

    def __str__(self):
        return f"{self.manufacturer_part_number} ({self.manufacturer})"
    
class ClassMaster(TimeStampedUserModel):
    """
    Class = one Noun + Modifier 1-3 combination, named by joining their names
    (e.g. Noun "BREAKER" + Modifier 1 "CIRCUIT" -> "BREAKER CIRCUIT").
    Filled and kept up to date from Classification Master by library/services/class_master.py
    (sync_classes); never edited by hand. combo_key makes each combination unique
    (NULL modifiers included, which a plain unique constraint on the FKs would not catch).
    """
    class_name = models.CharField(max_length=100, db_index=True)
    combo_key = models.CharField(max_length=64, unique=True)
    noun = models.ForeignKey('NounMaster', on_delete=models.CASCADE, related_name='classes')
    modifier1 = models.ForeignKey('ModifierMaster', null=True, blank=True, on_delete=models.CASCADE, related_name='+')
    modifier2 = models.ForeignKey('ModifierMaster', null=True, blank=True, on_delete=models.CASCADE, related_name='+')
    modifier3 = models.ForeignKey('ModifierMaster', null=True, blank=True, on_delete=models.CASCADE, related_name='+')
    # False when no Classification Master template uses the combination any more (kept, not deleted)
    is_active = models.BooleanField(default=True)
    # ---- Project 1101 (MM Auto Generate); Project 1100 does not use these ----
    # 4 digits from 1000, given once by library/services/project_codes.py, never changed
    class_code = models.CharField(max_length=4, unique=True, null=True, blank=True, editable=False)
    # added on the Class page of Project 1101. Without a Classification Master template it stays is_active=False,
    # so Project 1100 does not list it
    is_manual = models.BooleanField(default=False)
    # name shown in Project 1101 when an Admin changed it there; empty = class_name
    project_class_name = models.CharField(max_length=100, blank=True, default='')

    class Meta:
        db_table = "mdm_class_master"

    def __str__(self):
        return self.class_name

    @property
    def shown_name(self):
        """Name in Project 1101."""
        return self.project_class_name or self.class_name


class ItemMasterAttachments(TimeStampedUserModel):
    # Files attached to a material (Item Master 2: Attachment tab). Linked to the Material Code, so files
    # can be added before the enriched item is saved; ItemMaster is also set when an enriched item exists.
    item_code = models.ForeignKey('ItemSource', to_field='material_code', db_column='item_code',
                                  on_delete=models.CASCADE, null=True, blank=True,
                                  related_name='material_code_attachments')
    ItemMaster=models.ForeignKey('ItemMaster',on_delete=models.SET_NULL,null=True,blank=True,related_name='attachments')
    file = models.FileField(upload_to='item_master_attachments/%Y/%m/')
    file_name = models.CharField(max_length=255, blank=True)
    file_type = models.CharField(max_length=50, blank=True)
    file_size = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        db_table = "mdm_item_master_attachments"
        constraints = [
        ]

    def __str__(self):
        return f"{self.file_name} ({self.file_type})"


@receiver(post_delete, sender=ItemMasterAttachments)
def _delete_attachment_file(sender, instance, **kwargs):
    """Remove the stored file when its row is deleted (directly or by ItemMaster cascade)."""
    if instance.file:
        instance.file.delete(save=False)

class ItemMasterAttribute(TimeStampedUserModel):
    template = models.ForeignKey('ItemMaster', on_delete=models.CASCADE, related_name='attributes')
    attribute = models.ForeignKey('AttributeMaster',on_delete=models.CASCADE, related_name='ItemMaster_attributes')
    value= models.ForeignKey('ValueMaster',on_delete=models.CASCADE, blank=True,null=True,related_name='ItemMaster_attributes_values')
    sequence_number = models.IntegerField()
    mandatory = models.BooleanField(default=False)
    shortdescind = models.BooleanField(default=False)
    header = models.BooleanField(default=False)
    classid = models.CharField(max_length=100, null=True, blank=True)
    abbreviation = models.CharField(max_length=100, null=True, blank=True)
    datasource= models.ForeignKey('DataSourceMaster',on_delete=models.CASCADE, blank=True,null=True,related_name='ItemMaster_attributes_datasource')
    dataURL = models.CharField(max_length=2000, blank=True, null=True)

    class Meta:
        db_table = 'mdm_item_master_attributes'

        constraints = [
            models.UniqueConstraint(
                fields=['template', 'attribute','value'],
                name='uq_item_master_template_attribute_value'
            )
        ]

    def __str__(self):
        return f"{self.template} → {self.attribute}"
    

class DataSourceMaster(TimeStampedUserModel):    
    dataSource_value = models.CharField(max_length=40, unique=True)    
    
    class Meta:
        db_table = 'mdm_data_source_master'
        verbose_name = 'data source definitions'
        verbose_name_plural = 'data source definitions'

    def __str__(self):
        return f"{self.dataSource_value}"

# ---------------------------------------------------------------------------
# Manufacturer Part Number verification (Gemini + source evidence), Item Master 2
# ---------------------------------------------------------------------------

class MpnVerification(TimeStampedUserModel):
    """Latest verification result for one manufacturer + part number (also the result cache)."""
    STATUS_CHOICES = [
        ('VERIFIED', 'Verified'),
        ('PARTIAL', 'Partially Verified'),
        ('REVIEW', 'Review'),
        ('UNVERIFIED', 'Unverified'),
        ('INVALID', 'Invalid'),
    ]
    manufacturer = models.ForeignKey('ManufacturerDetails', on_delete=models.CASCADE, related_name='mpn_verifications')
    mpn = models.CharField(max_length=40)
    normalized_mpn = models.CharField(max_length=40, db_index=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='UNVERIFIED')
    product_name = models.CharField(max_length=255, blank=True, default='')
    product_category = models.CharField(max_length=255, blank=True, default='')
    manufacturer_match = models.BooleanField(default=False)
    source_url = models.CharField(max_length=2000, blank=True, default='')
    source_type = models.CharField(max_length=20, blank=True, default='')
    evidence_snippet = models.TextField(blank=True, default='')
    specs = models.JSONField(default=list, blank=True)      # extracted attributes with their own evidence check
    sources = models.JSONField(default=list, blank=True)    # every URL checked and what was found on it
    mismatch_notes = models.TextField(blank=True, default='')
    message = models.CharField(max_length=500, blank=True, default='')
    model_used = models.CharField(max_length=60, blank=True, default='')
    verified_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'mdm_mpn_verification'
        constraints = [
            models.UniqueConstraint(fields=['manufacturer', 'normalized_mpn'], name='uq_mpn_verification_mfr_mpn')
        ]

    def __str__(self):
        return f"{self.manufacturer_id} / {self.mpn}: {self.status}"


class MpnVerificationHistory(TimeStampedUserModel):
    """One row per verification run (automatic or manual), for traceability and the daily budget."""
    verification = models.ForeignKey('MpnVerification', on_delete=models.CASCADE, related_name='history')
    status = models.CharField(max_length=20)
    triggered_by = models.CharField(max_length=10, default='auto')   # auto | manual
    gemini_called = models.BooleanField(default=False)
    raw_response = models.JSONField(null=True, blank=True)
    sources_checked = models.JSONField(default=list, blank=True)
    error = models.CharField(max_length=500, blank=True, default='')

    class Meta:
        db_table = 'mdm_mpn_verification_history'
        ordering = ['-created_date']


class MaterialEditLock(models.Model):
    """Which open copy of Material Enrichment Update is editing a material code (library/edit_lock.py)."""
    item_code = models.CharField(max_length=18, primary_key=True)
    token = models.CharField(max_length=64)     # of the open copy that is editing
    user = models.ForeignKey('core.User', on_delete=models.CASCADE, related_name='+')
    started_at = models.DateTimeField()
    expires_at = models.DateTimeField()

    class Meta:
        db_table = 'mdm_material_edit_lock'


# ---------------------------------------------------------------------------
# Project 1101 (MM Auto Generate): its own materials, entered by hand, with a generated Material Code
# (library/project_views.py). Separate tables, so nothing of Project 1100 (lists, search, reports) reads them.
# ---------------------------------------------------------------------------

class ProjectMaterial(TimeStampedUserModel):
    project_code = models.CharField(max_length=8)
    # Class Code + Discipline Code + Part Number Indicator + serial (services/project_codes.py), given on Submit;
    # never changes. Both empty = a draft.
    material_code = models.CharField(max_length=12, unique=True, null=True, editable=False)
    serial = models.PositiveIntegerField(null=True, editable=False)
    submitted_date = models.DateTimeField(null=True, editable=False)
    submitted_by = models.IntegerField(null=True, editable=False)       # user id; may differ from who began the draft
    deleted_date = models.DateTimeField(null=True, editable=False)      # a deleted draft: shown nowhere, only counted
    class_master = models.ForeignKey('ClassMaster', on_delete=models.PROTECT, related_name='project_materials')
    discipline = models.ForeignKey('DisciplineMaster', on_delete=models.PROTECT, null=True, related_name='+')
    short_desc = models.CharField(max_length=40)            # generated, like po_text (services/project_texts.py)
    # not entered any more; still read by the search screens
    uom = models.ForeignKey('UomMaster', on_delete=models.PROTECT, null=True, related_name='+')
    material_group = models.ForeignKey('MaterialGroup', on_delete=models.PROTECT, null=True, related_name='+')
    company_code = models.CharField(max_length=5, blank=True, default='')
    part_number = models.CharField(max_length=40, blank=True, default='')
    basic_text = models.TextField(max_length=4000, blank=True, default='')
    internal_comments = models.TextField(max_length=4000, blank=True, default='')
    inspection_text = models.TextField(max_length=4000, blank=True, default='')
    po_text = models.TextField(max_length=4000, blank=True, default='')

    class Meta:
        db_table = 'mdm_project_material'
        constraints = [
            models.UniqueConstraint(fields=['project_code', 'serial'], name='uq_project_material_serial'),
            models.CheckConstraint(name='chk_project_material_code', check=models.Q(material_code__regex=r'^[0-9]{12}$')),
            models.CheckConstraint(name='chk_project_material_submitted', check=(
                models.Q(material_code__isnull=True, serial__isnull=True)
                | models.Q(material_code__isnull=False, serial__isnull=False))),
            models.CheckConstraint(name='chk_project_material_deleted', check=(
                models.Q(deleted_date__isnull=True) | models.Q(material_code__isnull=True))),
        ]

    def __str__(self):
        return f"{self.material_code or 'Draft'} - {self.short_desc}"


class ProjectMaterialAttribute(models.Model):
    """The texts are kept on the row: typed values are in no master, and a master record deleted in Project 1100
    neither blocks nor changes the material."""
    material = models.ForeignKey(ProjectMaterial, on_delete=models.CASCADE, related_name='attributes')
    attribute = models.ForeignKey('AttributeMaster', on_delete=models.SET_NULL, null=True, related_name='+')
    attribute_name = models.CharField(max_length=40)
    value = models.ForeignKey('ValueMaster', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    value_text = models.CharField(max_length=100, blank=True, default='')
    datasource = models.ForeignKey('DataSourceMaster', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    data_url = models.CharField(max_length=2000, blank=True, default='')
    mandatory = models.BooleanField(default=False)
    sequence_number = models.IntegerField()

    class Meta:
        db_table = 'mdm_project_material_attribute'
        ordering = ['sequence_number']
        constraints = [
            models.UniqueConstraint(fields=['material', 'attribute'], name='uq_project_material_attribute'),
        ]


class ProjectMaterialReference(models.Model):
    material = models.ForeignKey(ProjectMaterial, on_delete=models.CASCADE, related_name='references')
    manufacturer = models.ForeignKey('ManufacturerDetails', on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name='+')
    manufacturer_name = models.CharField(max_length=200)        # of the master record, or typed
    hers_number = models.CharField(max_length=18, blank=True, default='')
    manufacturer_part_number = models.CharField(max_length=40, blank=True, default='')
    oem_part_number = models.CharField(max_length=100, blank=True, default='')
    oem_model_number = models.CharField(max_length=100, blank=True, default='')
    oem_serial_number = models.CharField(max_length=64, blank=True, default='')
    drawing_number = models.CharField(max_length=64, blank=True, default='')
    position_number = models.CharField(max_length=35, blank=True, default='')
    tag_number = models.CharField(max_length=40, blank=True, default='')
    assembly_number = models.CharField(max_length=15, blank=True, default='')
    material_status = models.CharField(max_length=2, blank=True, default='')

    class Meta:
        db_table = 'mdm_project_material_reference'
        ordering = ['id']


class ProjectHersNumber(TimeStampedUserModel):
    """HERS Numbers given out in Project 1101, one per manufacturer and part number (services/hers_numbers.py).
    Rows are never removed, so a number is never given out twice."""
    project_code = models.CharField(max_length=8)
    hers_number = models.CharField(max_length=12, unique=True)
    manufacturer = models.ForeignKey('ManufacturerDetails', on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name='+')
    manufacturer_name = models.CharField(max_length=200)                            # of the master record, or typed
    manufacturer_number = models.CharField(max_length=10, blank=True, default='')   # empty for a typed manufacturer
    manufacturer_part_number = models.CharField(max_length=40)
    # the two texts in capitals with single spaces, to recognise the same part (longer: a capital can take more letters)
    name_key = models.CharField(max_length=400, editable=False)
    part_key = models.CharField(max_length=80, editable=False)

    class Meta:
        db_table = 'mdm_project_hers_number'
        constraints = [
            models.UniqueConstraint(fields=['project_code', 'part_key', 'name_key'], name='uq_project_hers_part'),
            models.CheckConstraint(name='chk_project_hers_number', check=models.Q(hers_number__regex=r'^[0-9]{12}$')),
        ]

    def __str__(self):
        return f"{self.hers_number} - {self.manufacturer_name} {self.manufacturer_part_number}"


class ProjectMaterialAttachment(TimeStampedUserModel):
    material = models.ForeignKey(ProjectMaterial, on_delete=models.CASCADE, related_name='attachments')
    file = models.FileField(upload_to='project_material_attachments/%Y/%m/')
    file_name = models.CharField(max_length=255)
    file_type = models.CharField(max_length=50)
    file_size = models.PositiveIntegerField()

    class Meta:
        db_table = 'mdm_project_material_attachment'
        ordering = ['id']


# the stored file goes with its row, as for the attachments of Project 1100
post_delete.connect(_delete_attachment_file, sender=ProjectMaterialAttachment)


class ProjectSerial(models.Model):
    """Last serial number given out in a project; the row is locked while a material is submitted."""
    project_code = models.CharField(max_length=8, primary_key=True)
    last_serial = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = 'mdm_project_serial'
