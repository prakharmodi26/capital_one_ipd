from rest_framework import serializers


class GuidelineVersionSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    sequence = serializers.IntegerField()
    markdown = serializers.CharField()
    contract_version = serializers.CharField()
    content_hash = serializers.CharField()
    created_by = serializers.CharField()
    created_at = serializers.DateTimeField()
    is_active = serializers.BooleanField()


class GuidelineSaveSerializer(serializers.Serializer):
    markdown = serializers.CharField()
    expected_sequence = serializers.IntegerField(min_value=1)
