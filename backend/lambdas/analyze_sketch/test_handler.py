"""Tests for analyze_sketch Lambda handler."""
import json
from unittest.mock import patch, MagicMock

# Import after patching boto3
with patch('boto3.client'):
    from handler import handler, analyze_with_bedrock


class TestAnalyzeWithBedrock:
    """Tests for the Bedrock analysis function."""

    def test_successful_analysis(self):
        """Bedrock returns valid garment type and description."""
        mock_client = MagicMock()
        mock_client.invoke_model.return_value = {
            'body': MagicMock(read=lambda: json.dumps({
                'content': [{'text': json.dumps({
                    'garment_type': 't-shirt',
                    'confidence': 0.92,
                    'description': 'Round neck t-shirt with star logo on chest, short sleeves'
                })}]
            }).encode())
        }

        result = analyze_with_bedrock(mock_client, "/9j/4A==")  # valid base64 JPEG header
        assert result['detectedType'] == 't-shirt'
        assert result['confidence'] == 0.92
        assert 'star logo' in result['description']

    def test_invalid_garment_type_returns_null(self):
        """If Bedrock returns a type not in VALID_GARMENT_TYPES, return null."""
        mock_client = MagicMock()
        mock_client.invoke_model.return_value = {
            'body': MagicMock(read=lambda: json.dumps({
                'content': [{'text': json.dumps({
                    'garment_type': 'spaceship',
                    'confidence': 0.5,
                    'description': 'Not a garment'
                })}]
            }).encode())
        }

        result = analyze_with_bedrock(mock_client, "base64data")
        assert result['detectedType'] is None
        assert result['confidence'] == 0

    def test_description_truncated_to_150_chars(self):
        """Description must be capped at 150 characters."""
        long_desc = "A" * 200
        mock_client = MagicMock()
        mock_client.invoke_model.return_value = {
            'body': MagicMock(read=lambda: json.dumps({
                'content': [{'text': json.dumps({
                    'garment_type': 'dress',
                    'confidence': 0.85,
                    'description': long_desc
                })}]
            }).encode())
        }

        result = analyze_with_bedrock(mock_client, "/9j/4A==")  # valid base64 JPEG header
        assert len(result['description']) <= 150

    def test_bedrock_timeout_returns_fallback(self):
        """On Bedrock timeout, return null fallback."""
        mock_client = MagicMock()
        mock_client.invoke_model.side_effect = Exception("Read timeout")

        result = analyze_with_bedrock(mock_client, "base64data")
        assert result['detectedType'] is None
        assert result['confidence'] == 0
        assert result['description'] is None

    def test_malformed_bedrock_response(self):
        """If Bedrock returns unparseable JSON, return fallback."""
        mock_client = MagicMock()
        mock_client.invoke_model.return_value = {
            'body': MagicMock(read=lambda: b'not json')
        }

        result = analyze_with_bedrock(mock_client, "base64data")
        assert result['detectedType'] is None
        assert result['confidence'] == 0


class TestHandler:
    """Tests for the Lambda handler function."""

    @patch('handler.bedrock_client')
    def test_handler_success(self, mock_bedrock):
        """Handler returns successful analysis via AppSync."""
        mock_bedrock.invoke_model.return_value = {
            'body': MagicMock(read=lambda: json.dumps({
                'content': [{'text': json.dumps({
                    'garment_type': 'hoodie',
                    'confidence': 0.88,
                    'description': 'Pullover hoodie with front pocket'
                })}]
            }).encode())
        }

        event = {
            'arguments': {
                'imageBase64': 'dGVzdA=='  # base64 of "test"
            }
        }
        result = handler(event, None)
        assert result['detectedType'] == 'hoodie'
        assert result['confidence'] == 0.88

    @patch('handler.bedrock_client')
    def test_handler_missing_image(self, mock_bedrock):
        """Handler returns fallback when imageBase64 is missing."""
        event = {'arguments': {}}
        result = handler(event, None)
        assert result['detectedType'] is None
        assert result['confidence'] == 0

    @patch('handler.bedrock_client')
    def test_handler_empty_image(self, mock_bedrock):
        """Handler returns fallback when imageBase64 is empty string."""
        event = {'arguments': {'imageBase64': ''}}
        result = handler(event, None)
        assert result['detectedType'] is None
        assert result['confidence'] == 0
