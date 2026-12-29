from django.db.models import Q
from rest_framework import serializers
from core.models import User
from .models import AttributeMaster, AttributeValuesUnits, ClassificationMaster, ClassificationMasterAttribute, ClassificationValue, ClassificationValueAttribute, DataSourceMaster, DisciplineMaster, ItemCategoryMaster, ItemMaster, ItemMasterAttribute, ItemMasterManufacturerReference, ItemSource, ManufacturerDetails, ManufacturerProfile, ManufacturerReferenceDetails, MaterialGroup, ModifierMaster, NounMaster, UomMaster, UploadJob, ValueMaster,ProjectConfiguration
from .models import ManufacturerReferenceDetails,TemplateMaster,TemplateAttribute
from .models import ItemMasterAttachments
import re

# class BookSerializer(serializers.ModelSerializer):
#     class Meta:
#         model = Book
#         fields = ['id', 'title', 'author', 'published_date']


# class StudentAddressSerializer(serializers.ModelSerializer):
#     class Meta:
#         model = StudentAddress
#         fields = ['street', 'city', 'zip_code']

# class StudentSerializer(serializers.ModelSerializer):
#     address = StudentAddressSerializer()  # Nested serializer

#     class Meta:
#         model = Student
#         fields = ['id', 'name', 'email', 'address']

#     def create(self, validated_data):
#         # Pop out nested address data
#         address_data = validated_data.pop('address')
#         student = Student.objects.create(**validated_data)
#         StudentAddress.objects.create(student=student, **address_data)
#         return student
    
#     def update(self, instance, validated_data):
#         address_data = validated_data.pop('address', None)

#         instance.name = validated_data.get('name', instance.name)
#         instance.email = validated_data.get('email', instance.email)
#         instance.save()

#         if address_data:
#             StudentAddress.objects.update_or_create(student=instance, defaults=address_data)

#         return instance

def normalize(value):
    if not value:
        return ""
    return re.sub(r'[\s_/-]', '', value).lower()
    
class UomMasterSerializer(serializers.ModelSerializer):
    class Meta:
        model = UomMaster
        fields = [
            'id',
            'uom_code',
            'uom_description',
            'created_date',
            'modified_date',
            'created_by',
            'modified_by',
        ]
        read_only_fields = ['id', 'created_date', 'modified_date','created_by', 'modified_by']


class UomMaster1Serializer(UomMasterSerializer):
    """Master 1 > UOM Master 1 only: the UOM Master fields plus a read-only usage status.

    usage_status = "Used" when at least one Item Source record has this UOM Code, else "Not Used".
    UomMaster1ViewSet annotates `is_used` in one query for the whole list; when a record comes without
    the annotation (e.g. the response to a create), it is worked out here the same way.
    """
    USED, NOT_USED = 'Used', 'Not Used'

    usage_status = serializers.SerializerMethodField()

    class Meta(UomMasterSerializer.Meta):
        fields = UomMasterSerializer.Meta.fields + ['usage_status']

    def get_usage_status(self, obj):
        is_used = getattr(obj, 'is_used', None)
        if is_used is None:
            is_used = ItemSource.objects.filter(uom__uom_code=obj.uom_code).exists()
        return self.USED if is_used else self.NOT_USED

class AttributeMasterSerializer(serializers.ModelSerializer):
    class Meta:
        model = AttributeMaster
        fields = [
            'id',
            'attribute_value',                     
            'created_date',
            'modified_date',
            'created_by',
            'modified_by',
        ]
        read_only_fields = ['id', 'created_date', 'modified_date','created_by', 'modified_by']     

    def validate(self, attrs):
        attribute_value = attrs.get("attribute_value")

        normalized_attribute_value = normalize(attribute_value)

        qs = AttributeMaster.objects.filter(
            normalized_attribute_value=normalized_attribute_value
        )

        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)

        if qs.exists():
            raise serializers.ValidationError( "Attribute value already exists.")

        return attrs


class AttributeMaster1Serializer(AttributeMasterSerializer):
    """Master 1 > Attribute Master 1 only: the Attribute Master fields plus a read-only usage status.

    usage_status = "Used" when at least one Classification Master template has this attribute, else "Not Used".
    AttributeMaster1ViewSet annotates `is_used` in one query for the whole list; when a record comes without
    the annotation (e.g. the response to a create), it is worked out here the same way.
    """
    USED, NOT_USED = 'Used', 'Not Used'

    usage_status = serializers.SerializerMethodField()

    class Meta(AttributeMasterSerializer.Meta):
        fields = AttributeMasterSerializer.Meta.fields + ['usage_status']

    def get_usage_status(self, obj):
        is_used = getattr(obj, 'is_used', None)
        if is_used is None:
            is_used = ClassificationMasterAttribute.objects.filter(attribute_id=obj.pk).exists()
        return self.USED if is_used else self.NOT_USED


class AttributeValuesUnitsSerializer(serializers.ModelSerializer):
    class Meta:
        model = AttributeValuesUnits
        fields = [
            'id',
            'attribute_units',
            'attribute_description',              
            'created_date',
            'modified_date',
            'created_by',
            'modified_by',
        ]
        read_only_fields = ['id', 'created_date', 'modified_date','created_by', 'modified_by']

class ManufacturerDetailsSerializer(serializers.ModelSerializer):
    class Meta:
        model = ManufacturerDetails
        fields = [
            'id',
            'manufacturer_code',    
            'manufacturer_name',        
            'website',
            'product_search_url',
            'created_date',
            'modified_date',
            'created_by',
            'modified_by',
        ]
        read_only_fields = ['id', 'created_date', 'modified_date','created_by', 'modified_by']

    def validate_product_search_url(self, value):
        value = (value or '').strip()
        if value and (not value.lower().startswith(('http://', 'https://')) or '{mpn}' not in value):
            raise serializers.ValidationError('Use a full http(s) address with {mpn} where the part number goes.')
        return value

    def validate_website(self, value):
        # stored as a bare domain: "https://www.skf.com/group" -> "skf.com"
        value = (value or '').strip().lower()
        value = re.sub(r'^https?://', '', value).split('/')[0]
        return re.sub(r'^www\.', '', value)


class ManufacturerDetails1Serializer(ManufacturerDetailsSerializer):
    """Master 1 > Manufacturer Details 1 only: the Manufacturer Details fields plus a read-only usage status.

    usage_status = "Used" when at least one Manufacturer Reference record has this manufacturer, else "Not Used".
    ManufacturerDetails1ViewSet annotates `is_used` in one query for the whole list; when a record comes without
    the annotation (e.g. the response to a create), it is worked out here the same way.
    """
    USED, NOT_USED = 'Used', 'Not Used'

    usage_status = serializers.SerializerMethodField()

    class Meta(ManufacturerDetailsSerializer.Meta):
        fields = ManufacturerDetailsSerializer.Meta.fields + ['usage_status']

    def get_usage_status(self, obj):
        is_used = getattr(obj, 'is_used', None)
        if is_used is None:
            is_used = ManufacturerReferenceDetails.objects.filter(manufacturer_id=obj.pk).exists()
        return self.USED if is_used else self.NOT_USED


class ManufacturerProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = ManufacturerProfile
        fields = [
            'id',
            'manufacturer_profile_ref',            
            'created_date',
            'modified_date',
            'created_by',
            'modified_by',
        ]
        read_only_fields = ['id', 'created_date', 'modified_date','created_by', 'modified_by']


class DisciplineMasterSerializer(serializers.ModelSerializer):
    class Meta:
        model = DisciplineMaster
        fields = [
            'id',
            'discipline',            
            'created_date',
            'modified_date',
            'created_by',
            'modified_by',
        ]
        read_only_fields = ['id', 'created_date', 'modified_date','created_by', 'modified_by']

class ProjectDisciplineSerializer(DisciplineMasterSerializer):
    """Discipline page in Project 1101: with the Discipline Code used in its Material Codes."""
    class Meta(DisciplineMasterSerializer.Meta):
        fields = [*DisciplineMasterSerializer.Meta.fields, 'discipline_code']
        read_only_fields = fields

class ItemCategoryMasterSerializer(serializers.ModelSerializer):
    class Meta:
        model = ItemCategoryMaster
        fields = [
            'id',
            'item_category',            
            'created_date',
            'modified_date',
            'created_by',
            'modified_by',
        ]
        read_only_fields = ['id', 'created_date', 'modified_date','created_by', 'modified_by']

class ValueMasterSerializer(serializers.ModelSerializer):
    class Meta:
        model = ValueMaster
        fields = [
            'id',
            'item_value_description',         
            'item_value_abbreviation',            
            'created_date',
            'modified_date',
            'created_by',
            'modified_by',
        ]
        read_only_fields = ['id', 'created_date', 'modified_date','created_by', 'modified_by']
    
    def validate(self, attrs):
        desc = attrs.get(
            "item_value_description",
            self.instance.item_value_description if self.instance else None
        )
        abbr = attrs.get(
            "item_value_abbreviation",
            self.instance.item_value_abbreviation if self.instance else None
        )

        normalized_desc = normalize(desc)
        normalized_abbr = normalize(abbr)

        qs = ValueMaster.objects.filter(
        normalized_description=normalized_desc,
        normalized_abbreviation=normalized_abbr)

        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)

        for obj in qs:
            if (
                normalize(obj.item_value_description) == normalized_desc
                and
                normalize(obj.item_value_abbreviation) == normalized_abbr
            ):
                raise serializers.ValidationError(
                    "Value with same description and abbreviation already exists."
                )

        return attrs        


class ValueMaster1Serializer(ValueMasterSerializer):
    """Master 1 > Value Master 1 only: the Value Master fields plus a read-only usage status.

    usage_status = "Used" when at least one Classification Value record has this value, else "Not Used".
    ValueMaster1ViewSet sets `is_used` for the whole list; when a record comes without it
    (e.g. the response to a create), it is worked out here the same way.
    """
    USED, NOT_USED = 'Used', 'Not Used'

    usage_status = serializers.SerializerMethodField()

    class Meta(ValueMasterSerializer.Meta):
        fields = ValueMasterSerializer.Meta.fields + ['usage_status']

    def get_usage_status(self, obj):
        is_used = getattr(obj, 'is_used', None)
        if is_used is None:
            is_used = ClassificationValueAttribute.objects.filter(value_id=obj.pk).exists()
        return self.USED if is_used else self.NOT_USED

        

class ManufacturerReferenceDetailsSerializer(serializers.ModelSerializer):
    
    manufacturer_code = serializers.CharField(source='manufacturer.manufacturer_code', read_only=True)
    manufacturer_name = serializers.CharField(source='manufacturer.manufacturer_name', read_only=True)
    manufacturer_number = serializers.CharField(source='manufacturer.manufacturer_code', read_only=True)

    class Meta:
        model = ManufacturerReferenceDetails
        fields = [
            'id',
            'hers_number',
            'material_number',          
            'manufacturer_part_number',
            'oem_part_number',
            'oem_model_number',
            'oem_serial_number',
            'drawing_number',
            'position_number',
            'tag_number',
            'assembly_number',
            'material_status',
            'created_date',
            'modified_date',
            'created_by',
            'modified_by', 
            'manufacturer',           
            'manufacturer_code',
            'manufacturer_name',
            'manufacturer_number',
        ]
        read_only_fields = ['id', 'created_date', 'modified_date', 'created_by', 'modified_by']
    
class ProjectConfigurationSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProjectConfiguration
        fields = [
            'id',
            'project_code',
            'client_name',
            'no_of_user',
            'coding_logic',
            'type_of_logic',
            'short_desc_delimiter',
            'nm_code_length',
            'seq_code_prefix',
            'remarks',                      
            'created_date',
            'modified_date',
            'created_by',
            'modified_by',
        ]
        read_only_fields = ['id', 'created_date', 'modified_date','created_by', 'modified_by']

class NounMasterSerializer(serializers.ModelSerializer):
    class Meta:
        model = NounMaster
        fields = [
            'id',
            'noun_name',            
            'created_date',
            'modified_date',
            'created_by',
            'modified_by',
        ]
        read_only_fields = ['id', 'created_date', 'modified_date','created_by', 'modified_by']


class NounMaster1Serializer(NounMasterSerializer):
    """Master 1 > Noun Master 1 only: the Noun Master fields plus a read-only usage status.

    usage_status = "Used" when at least one Classification Master template has this noun, else "Not Used".
    NounMaster1ViewSet annotates `is_used` in one query for the whole list; when a record comes without
    the annotation (e.g. the response to a create), it is worked out here the same way.
    """
    USED, NOT_USED = 'Used', 'Not Used'

    usage_status = serializers.SerializerMethodField()

    class Meta(NounMasterSerializer.Meta):
        fields = NounMasterSerializer.Meta.fields + ['usage_status']

    def get_usage_status(self, obj):
        is_used = getattr(obj, 'is_used', None)
        if is_used is None:
            is_used = ClassificationMaster.objects.filter(
                noun_id=obj.pk).exists()
        return self.USED if is_used else self.NOT_USED


class ModifierMasterSerializer(serializers.ModelSerializer):
    class Meta:
        model = ModifierMaster
        fields = [
            'id',
            'modifier_name',            
            'created_date',
            'modified_date',
            'created_by',
            'modified_by',
        ]
        read_only_fields = ['id', 'created_date', 'modified_date','created_by', 'modified_by']


class ModifierMaster1Serializer(ModifierMasterSerializer):
    """Master 1 > Modifier Master 1 only: the Modifier Master fields plus a read-only usage status.

    usage_status = "Used" when at least one Classification Master template has this modifier
    as Modifier 1, 2 or 3, else "Not Used".
    ModifierMaster1ViewSet annotates `is_used` in one query for the whole list; when a record comes without
    the annotation (e.g. the response to a create), it is worked out here the same way.
    """
    USED, NOT_USED = 'Used', 'Not Used'

    usage_status = serializers.SerializerMethodField()

    class Meta(ModifierMasterSerializer.Meta):
        fields = ModifierMasterSerializer.Meta.fields + ['usage_status']

    def get_usage_status(self, obj):
        is_used = getattr(obj, 'is_used', None)
        if is_used is None:
            is_used = ClassificationMaster.objects.filter(
                Q(modifier1_id=obj.pk) | Q(modifier2_id=obj.pk) | Q(modifier3_id=obj.pk)).exists()
        return self.USED if is_used else self.NOT_USED


class uploadJobSerializer(serializers.ModelSerializer):
    class Meta:
        model = UploadJob
        fields = [
            'id',
            'job_id',
            'status',
            'total_rows',
            'processed_rows',
            'report_file',
            'success_count',
            'failed_count',
            'error',
        ]
        read_only_fields = ['id', 'job_id']

    
class TemplateAttributeSerializer(serializers.ModelSerializer):
    attribute_details = AttributeMasterSerializer(source='attribute', read_only=True)
    class Meta:
        model = TemplateAttribute
        fields = [
            'id',            
            'attribute',
            'mandatory',
            'shortdescind',
            'header',
            'classid',
            'abbreviation',
            'sequence_number',
            'created_date',
            'created_by',
            'attribute_details',
        ]
        read_only_fields = ['id', 'created_date']


class TemplateMasterSerializer(serializers.ModelSerializer):
    attributes = TemplateAttributeSerializer(many=True)  # nested attributes
    noun_details = NounMasterSerializer(source='noun', read_only=True)
    modifier1_details = ModifierMasterSerializer(source='modifier1', read_only=True)
    modifier2_details = ModifierMasterSerializer(source='modifier2', read_only=True)
    modifier3_details = ModifierMasterSerializer(source='modifier3', read_only=True)

    class Meta:
        model = TemplateMaster
        fields = [
            'id',
            'template_id',
            'noun',
            'modifier1',
            'modifier2',
            'modifier3',
            'created_date',
            'modified_date',
            'created_by',
            'modified_by',
            'attributes',
            'noun_details',
            'modifier1_details',
            'modifier2_details',
            'modifier3_details',
        ]
        read_only_fields = ['id', 'created_date', 'modified_date', 'template_id']
    
    def validate(self, data):
        noun = data.get('noun')
        mod1 = data.get('modifier1')
        mod2 = data.get('modifier2')
        mod3 = data.get('modifier3')


        if noun is None:
            raise serializers.ValidationError("Noun must be set.")
        if mod1 is None and (mod2 is not None or mod3 is not None):
            raise serializers.ValidationError("Modifier1 must be set if Modifier2 or Modifier3 is set.")        
        if mod2 and not mod1:
            raise serializers.ValidationError("Modifier2 cannot be set without Modifier1.")
        if mod3 and not mod2:
            raise serializers.ValidationError("Modifier3 cannot be set without Modifier2.")

        # Prevent duplicate modifiers
        mods = [mod1, mod2, mod3]
        mods = [m for m in mods if m is not None]
        if len(mods) != len(set(mods)):
            raise serializers.ValidationError("Modifiers must be unique.")
        
        # -------------------------------
        # Prevent duplicate template
        # -------------------------------
        qs = TemplateMaster.objects.filter(
            noun=noun,
            modifier1=mod1,
            modifier2=mod2,
            modifier3=mod3,
        )

        # Exclude current instance on update
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)

        if qs.exists():
            raise serializers.ValidationError(
                "A template with the same noun and modifiers already exists."
            )

        return data
    
    def create(self, validated_data):
        attributes_data = validated_data.pop('attributes', [])
        template = TemplateMaster.objects.create(**validated_data)
        for attr_data in attributes_data:
            TemplateAttribute.objects.create(template=template, **attr_data)
        return template

    def update(self, instance, validated_data):
        attributes_data = validated_data.pop('attributes', None)

        # Update template fields
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        if attributes_data is not None:
            # Clear existing attributes and add new ones
            instance.attributes.all().delete()
            for attr_data in attributes_data:
                TemplateAttribute.objects.create(template=instance, **attr_data)

        return instance

class TemplateMasterDownloadSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    template_id = serializers.IntegerField()
    noun = serializers.CharField()
    modifier1 = serializers.CharField()
    modifier2 = serializers.CharField()
    modifier3 = serializers.CharField()
    sequence = serializers.IntegerField()
    attribute = serializers.CharField()
    mandatory = serializers.IntegerField()
    shortdescind = serializers.IntegerField()
    header = serializers.IntegerField()
    classid = serializers.CharField()
    abbreviation = serializers.CharField(allow_blank=True)
    created_date = serializers.DateTimeField()
    created_by = serializers.CharField()
    modified_date = serializers.DateTimeField()
    modified_by = serializers.CharField()
    
class ClassificationValueDownloadSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    template_id = serializers.IntegerField()
    item_code = serializers.IntegerField()
    noun = serializers.CharField()
    modifier1 = serializers.CharField()
    modifier2 = serializers.CharField()
    modifier3 = serializers.CharField()
    sequence = serializers.IntegerField()
    attribute = serializers.CharField()
    value = serializers.CharField()
    mandatory = serializers.IntegerField()
    shortdescind = serializers.IntegerField()
    header = serializers.IntegerField()
    classid = serializers.CharField()
    abbreviation = serializers.CharField(allow_blank=True)
    created_date = serializers.DateTimeField()
    created_by = serializers.CharField()
    modified_date = serializers.DateTimeField()
    modified_by = serializers.CharField()

    
class ClassificationMasterDownloadSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    template_id = serializers.IntegerField()
    noun = serializers.CharField()
    modifier1 = serializers.CharField()
    modifier2 = serializers.CharField()
    modifier3 = serializers.CharField()
    sequence = serializers.IntegerField()
    attribute = serializers.CharField()
    value = serializers.CharField()
    mandatory = serializers.IntegerField()
    shortdescind = serializers.IntegerField()
    header = serializers.IntegerField()
    classid = serializers.CharField()
    abbreviation = serializers.CharField(allow_blank=True)
    created_date = serializers.DateTimeField()
    created_by = serializers.CharField()
    modified_date = serializers.DateTimeField()
    modified_by = serializers.CharField()


    
class ClassificationAttributeSerializer(serializers.ModelSerializer):
    attribute_details = AttributeMasterSerializer(source='attribute', read_only=True)
    value_details = ValueMasterSerializer(source='value', read_only=True)
    class Meta:
        model = ClassificationValueAttribute
        fields = [
            'id',            
            'attribute',
            'mandatory',
            'shortdescind',
            'header',
            'classid',
            'abbreviation',
            'sequence_number',
            'created_date',
            'created_by',
            'attribute_details',
            'value_details'
            
        ]
        read_only_fields = ['id', 'created_date']


class ItemSourceSerializer(serializers.ModelSerializer):
    uom_code = serializers.CharField(source='uom.uom_code', read_only=True)
    discipline_discipline = serializers.CharField(source='discipline.discipline', read_only=True)
    material_group_id = serializers.CharField(source='material_group.material_group_id', read_only=True)
    material_group_description = serializers.CharField(source='material_group.material_desc', read_only=True)
    classification_template_code = serializers.CharField(source='classification_template.template_id',read_only=True)
    enriched_template_code = serializers.CharField(source='enriched_template.template_id',read_only=True)

    class Meta:
        model = ItemSource
        fields = [
            'id',
            'material_code',
            'short_desc',
            'uom',
            'uom_code',
            'discipline',
            'discipline_discipline',
            'material_group',
            'material_group_id',
            'material_group_description',
            'classification_template',
            'classification_template_code',
            'enriched_template',
            'enriched_template_code',
            'company_code',
            'basic_text',
            'internal_comments',
            'inspection_text',
            'po_text',
            'created_date',
            'modified_date',
            'created_by',
            'modified_by',            
        ]
        read_only_fields = ['id', 'created_date', 'modified_date','created_by', 'modified_by']

    def validate(self, data):
       classification_template = data.get('classification_template')

       if classification_template is None:
           raise serializers.ValidationError("classification_template is mandatory.")      
        
       return data
    


class ClassificationValueSerializer(serializers.ModelSerializer):
    attributes = ClassificationAttributeSerializer(many=True)  # nested attributes
    value=ValueMasterSerializer( read_only=True)
    noun_details = NounMasterSerializer(source='noun', read_only=True)
    modifier1_details = ModifierMasterSerializer(source='modifier1', read_only=True)
    modifier2_details = ModifierMasterSerializer(source='modifier2', read_only=True)
    modifier3_details = ModifierMasterSerializer(source='modifier3', read_only=True)
    template_id = serializers.IntegerField(write_only=True)
    item_code = serializers.IntegerField(write_only=True,   error_messages={
        'required': 'Material code is required.',
        'null': 'Material code cannot be null.',
        'invalid': 'Invalid material code.'
    })
    item_source_details=ItemSourceSerializer(source='item_code',read_only=True)    

    class Meta:
        model = ClassificationValue
        fields = [
            'id',
            'template_id',
            'noun',
            'modifier1',
            'modifier2',
            'modifier3',
            'item_code',
            'created_date',
            'modified_date',
            'created_by',
            'modified_by',
            'attributes',
            'value',
            'noun_details',
            'modifier1_details',
            'modifier2_details',
            'modifier3_details',
            'item_source_details',
            'isCompleted'
        ]
        read_only_fields = ['id', 'created_date', 'modified_date']
    
    def validate(self, data):
        noun = data.get('noun')
        mod1 = data.get('modifier1')
        mod2 = data.get('modifier2')
        mod3 = data.get('modifier3')


        if noun is None:
            raise serializers.ValidationError("Noun must be set.")
        if mod1 is None and (mod2 is not None or mod3 is not None):
            raise serializers.ValidationError("Modifier1 must be set if Modifier2 or Modifier3 is set.")        
        if mod2 and not mod1:
            raise serializers.ValidationError("Modifier2 cannot be set without Modifier1.")
        if mod3 and not mod2:
            raise serializers.ValidationError("Modifier3 cannot be set without Modifier2.")

        # Prevent duplicate modifiers
        mods = [mod1, mod2, mod3]
        mods = [m for m in mods if m is not None]
        if len(mods) != len(set(mods)):
            raise serializers.ValidationError("Modifiers must be unique.")
        
        # -------------------------------
        # Prevent duplicate template
        # -------------------------------
        qs = ClassificationValue.objects.filter(
            noun=noun,
            modifier1=mod1,
            modifier2=mod2,
            modifier3=mod3,
            template_id=data.get('template_id'),
            item_code=data.get('item_code')
        )

        #Exclude current instance on update
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)

        if qs.exists():
            raise serializers.ValidationError(
                "A template with the same noun and modifiers and material_code already exists."
            )

        return data
    
    def create(self, validated_data):
        attributes_data = validated_data.pop('attributes', [])
        template = ClassificationValue.objects.create(**validated_data)
        for attr_data in attributes_data:
            ClassificationValueAttribute.objects.create(template=template, **attr_data)
        return template

    def update(self, instance, validated_data):
        attributes_data = validated_data.pop('attributes', None)

        # Update template fields
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        if attributes_data is not None:
            # Clear existing attributes and add new ones
            instance.attributes.all().delete()
            for attr_data in attributes_data:
                ClassificationValueAttribute.objects.create(template=instance, **attr_data)

        return instance
    
    
class ClassificationMasterSerializer(serializers.ModelSerializer):
    attribute_details = AttributeMasterSerializer(source='attribute', read_only=True)    
    class Meta:
        model = ClassificationMasterAttribute
        fields = [
            'id',            
            'attribute',
            'mandatory',
            'shortdescind',
            'header',
            'classid',
            'abbreviation',
            'sequence_number',
            'created_date',
            'created_by',
            'attribute_details'            
        ]
        read_only_fields = ['id', 'created_date']


class ClassificationMasterSerializer(serializers.ModelSerializer):
    attributes = ClassificationMasterSerializer(many=True)  # nested attributes
    noun_details = NounMasterSerializer(source='noun', read_only=True)
    modifier1_details = ModifierMasterSerializer(source='modifier1', read_only=True)
    modifier2_details = ModifierMasterSerializer(source='modifier2', read_only=True)
    modifier3_details = ModifierMasterSerializer(source='modifier3', read_only=True)

    class Meta:
        model = ClassificationMaster
        fields = [
            'id',
            'template_id',
            'noun',
            'modifier1',
            'modifier2',
            'modifier3',
            'created_date',
            'modified_date',
            'created_by',
            'modified_by',
            'attributes',            
            'noun_details',
            'modifier1_details',
            'modifier2_details',
            'modifier3_details',
        ]
        read_only_fields = ['id', 'created_date', 'modified_date']
    
  
    
    def create(self, validated_data):
        attributes_data = validated_data.pop('attributes', [])
        template = ClassificationMaster.objects.create(**validated_data)
        for attr_data in attributes_data:
            ClassificationMasterAttribute.objects.create(template=template, **attr_data)
        return template

    def update(self, instance, validated_data):
        attributes_data = validated_data.pop('attributes', None)

        # Update template fields
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        if attributes_data is not None:
            # Clear existing attributes and add new ones
            instance.attributes.all().delete()
            for attr_data in attributes_data:
                ClassificationMasterAttribute.objects.create(template=instance, **attr_data)

        return instance
    
    
class MaterialGroupSerializer(serializers.ModelSerializer):
    class Meta:
        model = MaterialGroup
        fields = [
            'id',
            'material_group_id',
            'material_desc',
            'created_date',
            'modified_date',
            'created_by',
            'modified_by',
        ]
        read_only_fields = ['id', 'created_date', 'modified_date','created_by', 'modified_by']


class MaterialGroup1Serializer(MaterialGroupSerializer):
    """Master 1 > Material Group 1 only: the Material Group fields plus a read-only usage status.

    usage_status = "Used" when at least one Item Source record has this material group, else "Not Used".
    MaterialGroup1ViewSet annotates `is_used` in one query for the whole list; when a record comes without
    the annotation (e.g. the response to a create), it is worked out here the same way.
    """
    USED, NOT_USED = 'Used', 'Not Used'

    usage_status = serializers.SerializerMethodField()

    class Meta(MaterialGroupSerializer.Meta):
        fields = MaterialGroupSerializer.Meta.fields + ['usage_status']

    def get_usage_status(self, obj):
        is_used = getattr(obj, 'is_used', None)
        if is_used is None:
            is_used = ItemSource.objects.filter(material_group_id=obj.pk).exists()
        return self.USED if is_used else self.NOT_USED


class ItemMasterAttributeSerializer(serializers.ModelSerializer):
    attribute_details = AttributeMasterSerializer(source='attribute', read_only=True)
    value_details = ValueMasterSerializer(source='value', read_only=True)

    # Expose user-friendly names
    created_by_username = serializers.SerializerMethodField(read_only=True)
    modified_by_username = serializers.SerializerMethodField(read_only=True)

    # Accept either 'value' (PK) or 'value_id' from client
    value = serializers.PrimaryKeyRelatedField(queryset=ValueMaster.objects.all(), write_only=True, required=False)
    value_id = serializers.IntegerField(write_only=True, required=False)

    class Meta:
        model = ItemMasterAttribute
        fields = [
            'id',            
            'attribute',
            'value',
            'mandatory',
            'shortdescind',
            'header',
            'classid',
            'abbreviation',
            'sequence_number',
            'created_date',
            'created_by',
            'created_by_username',
            'modified_by_username',
            'attribute_details',
            'value_details',
            'value_id',
            'datasource',
            'dataURL',
        ]
        read_only_fields = ['id', 'created_date']

    def get_created_by_username(self, obj):
        try:
            return User.objects.get(id=obj.created_by).username if obj.created_by else None
        except User.DoesNotExist:
            return None

    def get_modified_by_username(self, obj):
        try:
            return User.objects.get(id=obj.modified_by).username if obj.modified_by else None
        except User.DoesNotExist:
            return None

    def validate(self, data):
        # If client provided value_id instead of value, resolve it to a ValueMaster instance
        if 'value' not in data and 'value_id' in data:
            try:
                data['value'] = ValueMaster.objects.get(pk=data.pop('value_id'))
            except ValueMaster.DoesNotExist:
                raise serializers.ValidationError({'value_id': 'Invalid value id'})
        # Ensure value exists (non-null)
        # if 'value' not in data or data['value'] is None:
        #     raise serializers.ValidationError({'value': 'Value must be provided for attribute.'})        
        #check dublicate attribute for same template
        if 'attribute' in data and 'template' in data:
            template = data['template']
            attribute = data['attribute']
            existing_qs = ItemMasterAttribute.objects.filter(template=template, attribute=attribute)
            if self.instance:
                existing_qs = existing_qs.exclude(pk=self.instance.pk)
            if existing_qs.exists():
                raise serializers.ValidationError({'attribute': 'This attribute is already assigned to the template.'})     
        return data
        


class ItemMasterManufacturerReferenceSerializer(serializers.ModelSerializer):
    
    manufacturer_code = serializers.CharField(source='manufacturer.manufacturer_code', read_only=True)
    manufacturer_name = serializers.CharField(source='manufacturer.manufacturer_name', read_only=True)
    manufacturer_number = serializers.CharField(source='manufacturer.manufacturer_code', read_only=True)

    # Expose user-friendly names
    created_by_username = serializers.SerializerMethodField(read_only=True)
    modified_by_username = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = ItemMasterManufacturerReference
        fields = [
            'id',
            'hers_number',
            'material_number',
            'manufacturer',
            'manufacturer_part_number',
            'oem_part_number',
            'oem_model_number',
            'oem_serial_number',
            'drawing_number',
            'position_number',
            'tag_number',
            'assembly_number',
            'material_status',
            'created_date',
            'modified_date',
            'created_by',
            'modified_by',            
            'created_by_username',
            'modified_by_username',
            'manufacturer_code',
            'manufacturer_name',
            'manufacturer_number',
        ]
        read_only_fields = ['id', 'created_date', 'modified_date', 'created_by', 'modified_by']

    def get_created_by_username(self, obj):
        try:
            return User.objects.get(id=obj.created_by).username if obj.created_by else None
        except User.DoesNotExist:
            return None

    def get_modified_by_username(self, obj):
        try:
            return User.objects.get(id=obj.modified_by).username if obj.modified_by else None
        except User.DoesNotExist:
            return None


class ItemMasterSerializer(serializers.ModelSerializer):
    attributes = ItemMasterAttributeSerializer(many=True,required=False)  # nested attributes
    manufacturerReferences = ItemMasterManufacturerReferenceSerializer(source='ItemMaster_references', many=True,required=False)
    value=ValueMasterSerializer( read_only=True)
    noun_details = NounMasterSerializer(source='noun', read_only=True)
    modifier1_details = ModifierMasterSerializer(source='modifier1', read_only=True)
    modifier2_details = ModifierMasterSerializer(source='modifier2', read_only=True)
    modifier3_details = ModifierMasterSerializer(source='modifier3', read_only=True)
    # Expose template_id and item_code for read and write (display on GET)
    template_id = serializers.IntegerField()
    # Allow client to pass classification PK as 'classification'
    classification = serializers.PrimaryKeyRelatedField(queryset=ClassificationValue.objects.all(), write_only=True, required=False, allow_null=True)

    # Accept material_code (not PK) from client, resolve to ItemSource instance and display it on GET
    item_code = serializers.SlugRelatedField(slug_field='material_code', queryset=ItemSource.objects.all())

      # Read-only display fields (not on model)
    uom_code = serializers.CharField(source='uom.uom_code', read_only=True)
    uom_description = serializers.CharField(source='uom.uom_description', read_only=True)
    discipline_discipline = serializers.CharField(source='discipline.discipline', read_only=True)
    material_group_id = serializers.IntegerField(source='material_group.id', read_only=True)
    material_group_description = serializers.CharField(source='material_group.material_desc', read_only=True)
    material_group_code = serializers.CharField(source='material_group.material_group_id', read_only=True)

    # Expose created_by/modified_by usernames
    created_by_username = serializers.SerializerMethodField(read_only=True)
    modified_by_username = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = ItemMaster
        fields = [
            'id',
            'template_id',
            'classification_id',            
            'noun',
            'modifier1',
            'modifier2',
            'modifier3',
            'item_code',
            'short_desc',
            'uom',
            'uom_code',
            'uom_description',
            'discipline',
            'discipline_discipline',
            'material_group',
            'material_group_id',
            'material_group_description',
            'material_group_code',
            'company_code',
            'basic_text',
            'internal_comments',
            'inspection_text',
            'po_text',
            'created_date',
            'modified_date',
            'created_by',
            'modified_by',
            'attributes',
            'value',
            'noun_details',
            'modifier1_details',
            'modifier2_details',
            'modifier3_details',
            'manufacturerReferences',
            'classification',
            'created_by_username',
            'modified_by_username',
        ]
        read_only_fields = ['id', 'created_date', 'modified_date']

    def get_created_by_username(self, obj):
        try:
            return User.objects.get(id=obj.created_by).username if obj.created_by else None
        except User.DoesNotExist:
            return None

    def get_modified_by_username(self, obj):
        try:
            return User.objects.get(id=obj.modified_by).username if obj.modified_by else None
        except User.DoesNotExist:
            return None
    
    def validate(self, data):
        noun = data.get('noun')
        mod1 = data.get('modifier1')
        mod2 = data.get('modifier2')
        mod3 = data.get('modifier3')


        if noun is None:
            raise serializers.ValidationError("Noun must be set.")
        if mod1 is None and (mod2 is not None or mod3 is not None):
            raise serializers.ValidationError("Modifier1 must be set if Modifier2 or Modifier3 is set.")        
        if mod2 and not mod1:
            raise serializers.ValidationError("Modifier2 cannot be set without Modifier1.")
        if mod3 and not mod2:
            raise serializers.ValidationError("Modifier3 cannot be set without Modifier2.")

        # Prevent duplicate modifiers
        mods = [mod1, mod2, mod3]
        mods = [m for m in mods if m is not None]
        if len(mods) != len(set(mods)):
            raise serializers.ValidationError("Modifiers must be unique.")
        
        # -------------------------------
        # Prevent duplicate template
        # -------------------------------
        qs = ItemMaster.objects.filter(
            noun=noun,
            modifier1=mod1,
            modifier2=mod2,
            modifier3=mod3,
            template_id=data.get('template_id'),
            item_code=data.get('item_code')
        )

        #Exclude current instance on update
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)

        if qs.exists():
            raise serializers.ValidationError(
                "A template with the same noun and modifiers and item_code already exists."
            )

        return data
    
    def create(self, validated_data, **kwargs):
        # Accept created_by/modified_by via kwargs passed from view
        created_by = kwargs.get('created_by')
        modified_by = kwargs.get('modified_by')

        # Pop nested fields (handle both serializer field name and source name)
        attributes_data = validated_data.pop('attributes', [])
        manu_reference_data = validated_data.pop('manufacturerReferences', None)
        # Accept either field name or source name for incoming nested manufacturer references
        if manu_reference_data is None:
            manu_reference_data = validated_data.pop('ItemMaster_references', [])
        else:
            # remove source name if present to avoid accidental assignment
            validated_data.pop('ItemMaster_references', None)

        # Create ItemMaster instance using only scalar fields
        if created_by is not None:
            validated_data['created_by'] = created_by
        if modified_by is not None:
            validated_data['modified_by'] = modified_by
        template = ItemMaster.objects.create(**validated_data)

        # Create related ItemMasterAttribute records (resolve value/value_id to ValueMaster)
        for attr_data in attributes_data:
            # resolve value if provided as value_id or numeric PK
            if 'value_id' in attr_data and 'value' not in attr_data:
                try:
                    attr_data['value'] = ValueMaster.objects.get(pk=attr_data.pop('value_id'))
                except ValueMaster.DoesNotExist:
                    raise serializers.ValidationError({'attributes': f"Invalid value_id: {attr_data.get('value_id')}"})
            elif 'value' in attr_data and not hasattr(attr_data['value'], '__class__'):
                # assume numeric pk
                try:
                    attr_data['value'] = ValueMaster.objects.get(pk=attr_data['value'])
                except ValueMaster.DoesNotExist:
                    raise serializers.ValidationError({'attributes': f"Invalid value: {attr_data.get('value')}"})

            # if 'value' not in attr_data or attr_data['value'] is None:
            #     raise serializers.ValidationError({'attributes': 'Each attribute must include a value'})

            # set audit fields
            if created_by is not None:
                attr_data['created_by'] = created_by
            if modified_by is not None:
                attr_data['modified_by'] = modified_by

            ItemMasterAttribute.objects.create(template=template, **attr_data)

        # Create or update related ItemMasterManufacturerReference records
        for manu_data in manu_reference_data:
            manu_id = manu_data.pop('id', None)

            # Resolve material_number when a material code string is provided
            material_num = manu_data.get('material_number')
            if material_num is not None and not isinstance(material_num, ItemSource):
                try:
                    manu_data['material_number'] = ItemSource.objects.get(material_code=material_num)
                except ItemSource.DoesNotExist:
                    raise serializers.ValidationError({'manufacturerReferences': f"Invalid material_number: {material_num}"})

            # set audit fields
            if created_by is not None:
                manu_data['created_by'] = created_by
            if modified_by is not None:
                manu_data['modified_by'] = modified_by

            if manu_id:
                # Update existing record if it exists
                mref = ItemMasterManufacturerReference.objects.filter(pk=manu_id).first()
                if mref:
                    for k, v in manu_data.items():
                        setattr(mref, k, v)
                    mref.ItemMaster = template
                    if modified_by is not None:
                        mref.modified_by = modified_by
                    mref.save()
                    continue

            ItemMasterManufacturerReference.objects.create(ItemMaster=template, **manu_data)

        return template

    def update(self, instance, validated_data, **kwargs):
        # Accept modified_by via kwargs passed from view
        modified_by = kwargs.get('modified_by')

        # Pop nested fields (handle both serializer field name and source name)
        attributes_data = validated_data.pop('attributes', None)
        manu_reference_data = validated_data.pop('manufacturerReferences', None)
        if manu_reference_data is None:
            manu_reference_data = validated_data.pop('ItemMaster_references', None)
        else:
            validated_data.pop('ItemMaster_references', None)

        # Update ItemMaster scalar fields only
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        if modified_by is not None:
            instance.modified_by = modified_by
        instance.save()

        # Replace attributes if provided
        if attributes_data is not None:
            instance.attributes.all().delete()
            for attr_data in attributes_data:
                # resolve value if provided as value_id or numeric PK
                if 'value_id' in attr_data and 'value' not in attr_data:
                    try:
                        attr_data['value'] = ValueMaster.objects.get(pk=attr_data.pop('value_id'))
                    except ValueMaster.DoesNotExist:
                        raise serializers.ValidationError({'attributes': f"Invalid value_id: {attr_data.get('value_id')}"})
                elif 'value' in attr_data and not hasattr(attr_data['value'], '__class__'):
                    # assume numeric pk
                    try:
                        attr_data['value'] = ValueMaster.objects.get(pk=attr_data['value'])
                    except ValueMaster.DoesNotExist:
                        raise serializers.ValidationError({'attributes': f"Invalid value: {attr_data.get('value')}"})

                # if 'value' not in attr_data or attr_data['value'] is None:
                #     raise serializers.ValidationError({'attributes': 'Each attribute must include a value'})

                # set tracking fields for attributes on update
                if modified_by is not None:
                    attr_data['modified_by'] = modified_by

                ItemMasterAttribute.objects.create(template=instance, **attr_data)

        # Replace manufacturer references if provided - update existing by id or recreate
        if manu_reference_data is not None:
            # Delete ones not present in incoming data
            incoming_ids = [m.get('id') for m in manu_reference_data if m.get('id')]
            # remove existing references that are not in incoming list
            if incoming_ids:
                instance.ItemMaster_references.exclude(pk__in=incoming_ids).delete()
            else:
                # no incoming ids => replace all
                instance.ItemMaster_references.all().delete()

            for manu_data in manu_reference_data:
                manu_id = manu_data.pop('id', None)

                # Resolve material_number when a material code string is provided
                material_num = manu_data.get('material_number')
                if material_num is not None and not isinstance(material_num, ItemSource):
                    try:
                        manu_data['material_number'] = ItemSource.objects.get(material_code=material_num)
                    except ItemSource.DoesNotExist:
                        raise serializers.ValidationError({'manufacturerReferences': f"Invalid material_number: {material_num}"})

                if manu_id:
                    mref = ItemMasterManufacturerReference.objects.filter(pk=manu_id).first()
                    if mref:
                        for k, v in manu_data.items():
                            setattr(mref, k, v)
                        mref.ItemMaster = instance
                        if modified_by is not None:
                            mref.modified_by = modified_by
                        mref.save()
                        continue

                # set tracking fields for new manufacturer references
                if modified_by is not None:
                    manu_data['modified_by'] = modified_by
                ItemMasterManufacturerReference.objects.create(ItemMaster=instance, **manu_data)

        return instance
    
class DataSourceMasterSerializer(serializers.ModelSerializer):
    class Meta:
        model = DataSourceMaster
        fields = [
            'id',
            'dataSource_value',                     
            'created_date',
            'modified_date',
            'created_by',
            'modified_by',
        ]
        read_only_fields = ['id', 'created_date', 'modified_date','created_by', 'modified_by']

class ManufacturerReferenceDetailsFuzzySerializer(serializers.ModelSerializer):
    match_percentage = serializers.FloatField(read_only=True, required=False)

    class Meta:
        model = ManufacturerReferenceDetails
        fields = [          
            'hers_number',
            'material_number',            
            'manufacturer_part_number',
            'oem_part_number',
            'oem_model_number',
            'oem_serial_number',
            'drawing_number',
            'position_number',
            'tag_number',
            'assembly_number',
            'material_status',                                       
            'match_percentage'
        ]
    

class ExistingItemSearchSerializer(serializers.ModelSerializer):
    """
    Read-only serializer for search results in 'existing' (source) mode.
    Flattens ClassificationValue + its ItemSource into the same keys that
    ItemMasterSerializer exposes, so the search result tables can render
    both modes without template changes.
    """
    noun_details = NounMasterSerializer(source='noun', read_only=True)
    modifier1_details = ModifierMasterSerializer(source='modifier1', read_only=True)
    modifier2_details = ModifierMasterSerializer(source='modifier2', read_only=True)
    modifier3_details = ModifierMasterSerializer(source='modifier3', read_only=True)
    template_id = serializers.IntegerField(read_only=True)
    item_code = serializers.CharField(source='item_code.material_code', read_only=True)
    short_desc = serializers.CharField(source='item_code.short_desc', read_only=True)
    company_code = serializers.CharField(source='item_code.company_code', read_only=True)
    basic_text = serializers.CharField(source='item_code.basic_text', read_only=True, allow_null=True)
    internal_comments = serializers.CharField(source='item_code.internal_comments', read_only=True, allow_null=True)
    inspection_text = serializers.CharField(source='item_code.inspection_text', read_only=True, allow_null=True)
    po_text = serializers.CharField(source='item_code.po_text', read_only=True, allow_null=True)
    uom_code = serializers.CharField(source='item_code.uom.uom_code', read_only=True)
    uom_description = serializers.CharField(source='item_code.uom.uom_description', read_only=True)
    discipline_discipline = serializers.CharField(source='item_code.discipline.discipline', read_only=True)
    material_group_description = serializers.CharField(source='item_code.material_group.material_desc', read_only=True)
    material_group_code = serializers.CharField(source='item_code.material_group.material_group_id', read_only=True)

    class Meta:
        model = ClassificationValue
        fields = [
            'id',
            'template_id',
            'item_code',
            'noun',
            'modifier1',
            'modifier2',
            'modifier3',
            'noun_details',
            'modifier1_details',
            'modifier2_details',
            'modifier3_details',
            'short_desc',
            'company_code',
            'basic_text',
            'internal_comments',
            'inspection_text',
            'po_text',
            'uom_code',
            'uom_description',
            'discipline_discipline',
            'material_group_description',
            'material_group_code',
            'isCompleted',
        ]
        read_only_fields = fields


class ExistingSourceItemSearchSerializer(serializers.ModelSerializer):
    """
    Read-only serializer for 'existing' mode search results built on ItemSource, so items
    without a ClassificationValue record are included. Emits the same keys as
    ExistingItemSearchSerializer; noun/modifiers/template come from the item's classification
    template. Expects classification_template__noun/modifiers, uom, discipline, material_group
    select_related and material_code_classification prefetched.
    """
    template_id = serializers.IntegerField(source='classification_template_id', read_only=True)
    item_code = serializers.CharField(source='material_code', read_only=True)
    noun = serializers.IntegerField(source='classification_template.noun_id', read_only=True, allow_null=True)
    modifier1 = serializers.IntegerField(source='classification_template.modifier1_id', read_only=True, allow_null=True)
    modifier2 = serializers.IntegerField(source='classification_template.modifier2_id', read_only=True, allow_null=True)
    modifier3 = serializers.IntegerField(source='classification_template.modifier3_id', read_only=True, allow_null=True)
    noun_details = NounMasterSerializer(source='classification_template.noun', read_only=True)
    modifier1_details = ModifierMasterSerializer(source='classification_template.modifier1', read_only=True)
    modifier2_details = ModifierMasterSerializer(source='classification_template.modifier2', read_only=True)
    modifier3_details = ModifierMasterSerializer(source='classification_template.modifier3', read_only=True)
    uom_code = serializers.CharField(source='uom.uom_code', read_only=True)
    uom_description = serializers.CharField(source='uom.uom_description', read_only=True)
    discipline_discipline = serializers.CharField(source='discipline.discipline', read_only=True)
    material_group_description = serializers.CharField(source='material_group.material_desc', read_only=True)
    material_group_code = serializers.CharField(source='material_group.material_group_id', read_only=True)
    isCompleted = serializers.SerializerMethodField()

    class Meta:
        model = ItemSource
        fields = ExistingItemSearchSerializer.Meta.fields
        read_only_fields = fields

    def get_isCompleted(self, obj):
        # Uses the prefetched ClassificationValue records; source-only items have none
        return any(cv.isCompleted for cv in obj.material_code_classification.all())


class ItemMasterAttachmentSerializer(serializers.ModelSerializer):
    """Read-only listing of one attachment (Item Master 2 Attachment tab). Upload / delete
    are handled by ItemMasterAttachmentAPIView; the file itself is served by its download endpoint."""
    created_by_username = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = ItemMasterAttachments
        fields = ['id', 'ItemMaster', 'item_code', 'file_name', 'file_type', 'file_size',
                  'created_date', 'created_by_username']
        read_only_fields = fields

    def get_created_by_username(self, obj):
        try:
            return User.objects.get(id=obj.created_by).username if obj.created_by else None
        except User.DoesNotExist:
            return None
